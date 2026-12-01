"""Tests for repository connectors, SAP import, file/metadata mapping and document addition."""
import base64
import io
import shutil
import tempfile
from pathlib import Path

from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import TestCase, override_settings
from django.urls import reverse
from openpyxl import load_workbook
from rest_framework.test import APIClient

from api.connectors import ConnectorError, LocalFolderConnector
from api.connectors.google_drive import FOLDER_MIME, GoogleDriveConnector, extract_folder_id
from api.connectors.onedrive import OneDriveConnector, encode_sharing_url
from api.models import CustomUser, DrawingDocument, IndexedFile, RepositorySource, SapMetadata
from api.services.filename_parser import parse_file_name
from api.services.indexing import scan_and_map
from api.services.sap_import import import_sap_metadata

SAP_CSV = (
    'DOKNR,DOKAR,DOKTL,DOKVR,DKTXT,Revision,WERKS,EQUNR,Extra Column\n'
    '0000000000000010000234,DRW,000,00,Pump layout,A,P100,EQ-044,foo\n'
    '0000000000000010000234,DRW,000,01,Pump layout rev 1,B,P100,EQ-044,\n'
    '10000999,DRW,000,00,Boiler P&ID,C,P200,EQ-201,\n'
    '10005555,DRW,000,00,Not in repository,A,P200,,\n'
)


class FileNameParserTests(TestCase):
    def test_sap_key_pattern(self):
        p = parse_file_name('0000000000000010000234_DRW_000_01.dwg')
        self.assertEqual((p.number, p.type, p.part, p.version), ('0000000000000010000234', 'DRW', '000', '01'))

    def test_dash_pattern_and_plain_number(self):
        self.assertEqual(parse_file_name('10000234-DRW-000-00.pdf').type, 'DRW')
        self.assertEqual(parse_file_name('10000999.tif').number, '10000999')
        self.assertEqual(parse_file_name('10000999_Rev02.pdf').version, '02')


class RepositoryTestBase(TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp())
        (self.tmp / 'Plant A').mkdir()
        (self.tmp / '0000000000000010000234_DRW_000_01.dwg').write_bytes(b'DWG-CONTENT')
        (self.tmp / 'Plant A' / '10000999.pdf').write_bytes(b'%PDF-1.4 test')
        (self.tmp / 'Plant A' / 'random_sketch.tif').write_bytes(b'TIFF')
        (self.tmp / 'notes.docx').write_bytes(b'ignored by extension filter')
        (self.tmp / '~$temp.dwg').write_bytes(b'office lock file')
        self.source = RepositorySource.objects.create(
            name='Share', source_type='local', location=str(self.tmp), allowed_extensions='dwg,pdf,tif,txt')
        self.admin = CustomUser.objects.create_user(username='adm', password='x', role='Admin')
        self.viewer = CustomUser.objects.create_user(username='view', password='x', role='Viewer')
        self.client = APIClient()

    def tearDown(self):
        shutil.rmtree(self.tmp, ignore_errors=True)


class LocalConnectorTests(RepositoryTestBase):
    def test_lists_only_accepted_files(self):
        conn = LocalFolderConnector(str(self.tmp), extensions=['dwg', 'pdf', 'tif'])
        names = sorted(f.relative_path for f in conn.list_files())
        self.assertEqual(names, ['0000000000000010000234_DRW_000_01.dwg', 'Plant A/10000999.pdf',
                                 'Plant A/random_sketch.tif'])

    def test_read_and_path_traversal_guard(self):
        conn = LocalFolderConnector(str(self.tmp))
        self.assertEqual(b''.join(conn.iter_content('Plant A/10000999.pdf')), b'%PDF-1.4 test')
        with self.assertRaises(ConnectorError):
            list(conn.iter_content('../outside.txt'))

    def test_upload_never_overwrites(self):
        conn = LocalFolderConnector(str(self.tmp))
        first = conn.upload('new.pdf', io.BytesIO(b'1'), 1, subfolder='Uploads')
        second = conn.upload('new.pdf', io.BytesIO(b'2'), 1, subfolder='Uploads')
        self.assertEqual(first.relative_path, 'Uploads/new.pdf')
        self.assertEqual(second.relative_path, 'Uploads/new (1).pdf')

    def test_missing_folder(self):
        with self.assertRaises(ConnectorError):
            list(LocalFolderConnector(str(self.tmp / 'nope')).list_files())


class ImportAndMappingTests(RepositoryTestBase):
    def _import(self):
        csv = io.BytesIO(SAP_CSV.encode('utf-8'))
        return import_sap_metadata(csv, file_name='sap.csv')

    def test_import_maps_columns_and_keeps_extra(self):
        result = self._import()
        self.assertEqual(result['created'], 4)
        self.assertIn('Extra Column', result['unmapped_columns'])
        rec = SapMetadata.objects.get(document_number='0000000000000010000234', document_version='00')
        self.assertEqual(rec.normalized_number, '10000234')
        self.assertEqual(rec.extra, {'Extra Column': 'foo'})
        # Re-import updates instead of duplicating
        self.assertEqual(self._import()['updated'], 4)
        self.assertEqual(SapMetadata.objects.count(), 4)

    def test_scan_map_and_search(self):
        self._import()
        summary = scan_and_map([self.source])
        self.assertEqual(summary['scans'][0]['found'], 3)
        self.assertEqual(summary['scans'][0]['error'], '')

        dwg = IndexedFile.objects.get(file_type='dwg')
        self.assertEqual(dwg.mapping_status, 'Matched')
        self.assertEqual(dwg.sap_metadata.document_version, '01')
        self.assertEqual(IndexedFile.objects.get(file_type='pdf').mapping_status, 'Matched')
        self.assertEqual(IndexedFile.objects.get(file_type='tif').mapping_status, 'Unmatched')
        self.assertEqual(SapMetadata.objects.get(document_number='10005555').mapping_status, 'No File')

        doc = DrawingDocument.objects.get(indexed_file=dwg)
        self.assertEqual((doc.title, doc.revision, doc.plant, doc.origin), ('Pump layout rev 1', 'B', 'P100', 'Repository'))
        self.assertEqual(doc.annotations_kv.get('equipment'), 'EQ-044')

        resp = self.client.get(reverse('document-list'), {'revision': 'C'})
        self.assertEqual([d['title'] for d in resp.data], ['Boiler P&ID'])
        self.assertEqual(resp.data[0]['source'], 'Share')
        self.assertTrue(resp.data[0]['fileUrl'].endswith(f"/api/documents/{resp.data[0]['id']}/file/"))

        # Pagination & ordering are opt-in
        page = self.client.get(reverse('document-list'), {'page_size': 2, 'ordering': 'title'})
        self.assertEqual(page.data['count'], 3)
        self.assertEqual(len(page.data['results']), 2)

        # The original file is streamed from the repository
        file_resp = self.client.get(reverse('document-file', kwargs={'pk': doc.pk}))
        self.assertEqual(b''.join(file_resp.streaming_content), b'DWG-CONTENT')

    def test_removed_file_is_flagged_missing(self):
        scan_and_map([self.source])
        (self.tmp / 'Plant A' / 'random_sketch.tif').unlink()
        result = scan_and_map([self.source])
        self.assertEqual(result['scans'][0]['missing'], 1)
        doc = DrawingDocument.objects.get(file_name='random_sketch.tif')
        self.assertEqual(doc.mapping_status, 'File Missing')

    def test_failed_scan_does_not_mark_files_missing(self):
        scan_and_map([self.source])
        self.source.location = str(self.tmp / 'unreachable')
        self.source.save()
        result = scan_and_map([self.source])
        self.assertTrue(result['scans'][0]['error'])
        self.assertEqual(IndexedFile.objects.filter(is_missing=True).count(), 0)
        self.source.refresh_from_db()
        self.assertEqual(self.source.last_scan_status, 'Failed')

    def test_validation_endpoints_admin_only(self):
        self._import()
        scan_and_map([self.source])
        self.client.force_authenticate(self.viewer)
        self.assertEqual(self.client.get(reverse('validation_summary')).status_code, 403)

        self.client.force_authenticate(self.admin)
        summary = self.client.get(reverse('validation_summary')).data
        self.assertEqual(summary['files_total'], 3)
        self.assertEqual(summary['sap_records_total'], 4)

        report = self.client.get(reverse('validation_report'))
        wb = load_workbook(io.BytesIO(report.content))
        self.assertIn('Unmatched SAP Metadata', wb.sheetnames)
        self.assertEqual(wb['Files Without Metadata'].max_row, 2)  # header + random_sketch.tif

    def test_sap_import_endpoint(self):
        self.client.force_authenticate(self.admin)
        upload = SimpleUploadedFile('sap.csv', SAP_CSV.encode('utf-8'), content_type='text/csv')
        resp = self.client.post(reverse('sap-metadata-import-file'), {'file': upload}, format='multipart')
        self.assertEqual(resp.status_code, 201, resp.data)
        self.assertEqual(resp.data['created'], 4)

    def test_source_api_rejects_secrets_in_config(self):
        self.client.force_authenticate(self.admin)
        resp = self.client.post(reverse('source-list'), {
            'name': 'OD', 'source_type': 'onedrive', 'location': 'https://x', 'config': {'client_secret': 's'},
        }, format='json')
        self.assertEqual(resp.status_code, 400)


class DocumentAdditionTests(RepositoryTestBase):
    def test_upload_goes_to_repository(self):
        self.source.is_upload_target = True
        self.source.upload_subfolder = 'Uploads'
        self.source.save()
        upload = SimpleUploadedFile('10007777_DRW_000_00.pdf', b'%PDF new', content_type='application/pdf')
        resp = self.client.post(reverse('document-list'), {
            'document': '10007777', 'title': 'New pump drawing', 'revision': 'A', 'document_file': upload,
        }, format='multipart')
        self.assertEqual(resp.status_code, 201, resp.data)
        self.assertEqual(resp.data['origin'], 'Upload')
        self.assertEqual(resp.data['revision'], 'A')
        self.assertTrue((self.tmp / 'Uploads' / '10007777_DRW_000_00.pdf').exists())

        # A later scan keeps the manually entered metadata
        scan_and_map([self.source])
        doc = DrawingDocument.objects.get(pk=resp.data['id'])
        self.assertEqual((doc.title, doc.mapping_status), ('New pump drawing', 'Manual'))
        self.assertEqual(DrawingDocument.objects.filter(file_name='10007777_DRW_000_00.pdf').count(), 1)

    def test_rejects_disallowed_type_and_missing_fields(self):
        bad = SimpleUploadedFile('virus.exe', b'MZ')
        resp = self.client.post(reverse('document-list'), {'document': 'X', 'title': 'T', 'document_file': bad},
                                format='multipart')
        self.assertEqual(resp.status_code, 400)
        resp = self.client.post(reverse('document-list'), {'document': '', 'title': 'T', 'file_name': 'a.pdf'},
                                format='json')
        self.assertEqual(resp.status_code, 400)
        self.assertIn('document', resp.data)

    def test_json_create_still_works_without_file(self):
        resp = self.client.post(reverse('document-list'), {
            'document': 'DOC-1', 'title': 'Manual', 'fileName': 'm.pdf', 'tags': ['a'],
        }, format='json')
        self.assertEqual(resp.status_code, 201, resp.data)
        self.assertEqual(resp.data['origin'], 'Manual')


# ---------------------------------------------------------------------------
# Cloud connectors with fake transports (no network)
# ---------------------------------------------------------------------------
class FakeResponse:
    def __init__(self, status=200, payload=None, content=b''):
        self.status_code = status
        self._payload = payload or {}
        self._content = content
        self.text = str(payload)
        self.headers = {}

    def json(self):
        return self._payload

    def iter_content(self, chunk_size=1):
        yield self._content

    def close(self):
        pass


class FakeGraphSession:
    def __init__(self):
        self.calls = []

    def request(self, method, url, headers=None, **kwargs):
        self.calls.append((method, url, headers))
        if '/shares/' in url:
            return FakeResponse(payload={'id': 'ROOT', 'name': 'Drawings', 'folder': {},
                                         'parentReference': {'driveId': 'D1'}})
        if url.endswith('/items/ROOT/children'):
            return FakeResponse(payload={'value': [
                {'id': 'F1', 'name': '10000999.pdf', 'size': 10, 'file': {'mimeType': 'application/pdf'},
                 'lastModifiedDateTime': '2026-01-02T03:04:05Z', 'webUrl': 'https://sp/10000999.pdf'},
                {'id': 'SUB', 'name': 'Plant B', 'folder': {'childCount': 1}},
                {'id': 'X', 'name': 'skip.docx', 'file': {}},
            ]})
        if url.endswith('/items/SUB/children'):
            return FakeResponse(payload={'value': [
                {'id': 'F2', 'name': 'a.dwg', 'size': 5, 'file': {}, 'lastModifiedDateTime': None},
            ]})
        if url.endswith('/items/F1/content'):
            return FakeResponse(content=b'PDFBYTES')
        return FakeResponse(status=404)


@override_settings(ONEDRIVE_ACCESS_TOKEN='test-token')
class OneDriveConnectorTests(TestCase):
    def test_sharing_url_encoding(self):
        url = 'https://onedrive.live.com/redir?resid=1231244193912!12&authKey=1201919!12921!1'
        token = encode_sharing_url(url)
        self.assertTrue(token.startswith('u!'))
        self.assertEqual(base64.urlsafe_b64decode(token[2:] + '=' * (-len(token[2:]) % 4)).decode(), url)

    def test_list_and_download(self):
        session = FakeGraphSession()
        conn = OneDriveConnector('https://contoso.sharepoint.com/:f:/s/eng/abc', extensions=['pdf', 'dwg'],
                                 session=session)
        files = sorted(conn.list_files(), key=lambda f: f.relative_path)
        self.assertEqual([f.relative_path for f in files], ['10000999.pdf', 'Plant B/a.dwg'])
        self.assertEqual(files[0].external_id, 'D1|F1')
        self.assertEqual(files[0].web_url, 'https://sp/10000999.pdf')
        self.assertEqual(b''.join(conn.iter_content('D1|F1')), b'PDFBYTES')
        self.assertEqual(session.calls[0][2]['Authorization'], 'Bearer test-token')

    def test_missing_credentials(self):
        with override_settings(ONEDRIVE_ACCESS_TOKEN='', ONEDRIVE_TENANT_ID=''):
            conn = OneDriveConnector('https://contoso.sharepoint.com/x', session=FakeGraphSession())
            with self.assertRaises(ConnectorError):
                list(conn.list_files())


class FakeDriveRequest:
    def __init__(self, result):
        self.result = result

    def execute(self, num_retries=0):
        return self.result


class FakeDriveFiles:
    TREE = {
        'ROOTFOLDER123': [
            {'id': 'p1', 'name': '10000999.pdf', 'mimeType': 'application/pdf', 'size': '12',
             'modifiedTime': '2026-03-01T00:00:00.000Z', 'webViewLink': 'https://drive/p1'},
            {'id': 'sub', 'name': 'Sub', 'mimeType': FOLDER_MIME},
            {'id': 'gdoc', 'name': 'Notes', 'mimeType': 'application/vnd.google-apps.document'},
            {'id': 'sc', 'name': 'shortcut.dwg', 'mimeType': 'application/vnd.google-apps.shortcut',
             'shortcutDetails': {'targetId': 'real-dwg', 'targetMimeType': 'image/vnd.dwg'}},
        ],
        'sub': [{'id': 't1', 'name': 'scan.tif', 'mimeType': 'image/tiff', 'size': '3'}],
    }

    def get(self, fileId, **kw):
        return FakeDriveRequest({'id': fileId, 'name': 'Drawings', 'mimeType': FOLDER_MIME})

    def list(self, q, **kw):
        folder = q.split("'")[1]
        return FakeDriveRequest({'files': self.TREE.get(folder, [])})


class FakeDriveService:
    def files(self):
        return FakeDriveFiles()


class GoogleDriveConnectorTests(TestCase):
    def test_folder_id_extraction(self):
        fid = '1AbCdEfGhIjKlMnOp_qr-ST'
        for url in (f'https://drive.google.com/drive/folders/{fid}?usp=sharing',
                    f'https://drive.google.com/drive/u/0/folders/{fid}',
                    f'https://drive.google.com/open?id={fid}', fid):
            self.assertEqual(extract_folder_id(url), fid)
        with self.assertRaises(ConnectorError):
            extract_folder_id('not a link')

    def test_list_files_recurses_and_resolves_shortcuts(self):
        conn = GoogleDriveConnector('https://drive.google.com/drive/folders/ROOTFOLDER123',
                                    extensions=['pdf', 'dwg', 'tif'], service=FakeDriveService())
        files = {f.relative_path: f for f in conn.list_files()}
        self.assertEqual(set(files), {'10000999.pdf', 'shortcut.dwg', 'Sub/scan.tif'})
        self.assertEqual(files['shortcut.dwg'].external_id, 'real-dwg')
        self.assertEqual(files['10000999.pdf'].size, 12)

    def test_missing_credentials(self):
        with override_settings(GOOGLE_SERVICE_ACCOUNT_FILE='', GOOGLE_SERVICE_ACCOUNT_JSON='', GOOGLE_API_KEY=''):
            conn = GoogleDriveConnector('ROOTFOLDER123')
            with self.assertRaises(ConnectorError):
                list(conn.list_files())
