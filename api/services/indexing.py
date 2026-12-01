"""
Part 1 of the scope: scan repository folders, map files to SAP metadata and
publish every indexed file as a searchable DrawingDocument.

    scan_source(source)   -> refresh IndexedFile rows for one repository
    run_mapping()         -> link IndexedFile <-> SapMetadata, flag duplicates
    sync_documents()      -> create/update DrawingDocument rows for search
    scan_and_map(sources) -> all of the above
"""
import logging
import os
from collections import defaultdict
from dataclasses import asdict, dataclass, field

from django.db import transaction
from django.utils import timezone

from ..connectors import ConnectorError, get_connector
from ..models import DrawingDocument, IndexedFile, RepositorySource, SapMetadata, normalize_document_number
from .filename_parser import parse_file_name

logger = logging.getLogger(__name__)
BATCH = 500


@dataclass
class ScanResult:
    source: str
    found: int = 0
    created: int = 0
    updated: int = 0
    missing: int = 0
    restored: int = 0
    error: str = ''

    def as_dict(self):
        return asdict(self)


# ---------------------------------------------------------------------------
# Scanning
# ---------------------------------------------------------------------------
def _apply_parsed(obj: IndexedFile):
    parsed = parse_file_name(obj.file_name)
    obj.parsed_number = parsed.number[:100]
    obj.parsed_type = parsed.type[:20]
    obj.parsed_part = parsed.part[:20]
    obj.parsed_version = parsed.version[:20]


def scan_source(source: RepositorySource) -> ScanResult:
    result = ScanResult(source=source.name)
    now = timezone.now()
    source.last_scan_status = 'Running'
    source.save(update_fields=['last_scan_status'])

    existing = {f.external_id: f for f in IndexedFile.objects.filter(source=source)}
    seen = set()
    to_create, to_update = [], []
    update_fields = ['file_name', 'relative_path', 'file_type', 'file_size', 'last_modified', 'web_url',
                     'parsed_number', 'parsed_type', 'parsed_part', 'parsed_version', 'is_missing', 'last_seen']
    try:
        connector = get_connector(source)
        for remote in connector.list_files():
            result.found += 1
            seen.add(remote.external_id)
            obj = existing.get(remote.external_id)
            if obj is None:
                obj = IndexedFile(source=source, external_id=remote.external_id)
                to_create.append(obj)
            else:
                if obj.is_missing:
                    result.restored += 1
                to_update.append(obj)
            obj.file_name = remote.name[:255]
            obj.relative_path = remote.relative_path[:1000]
            obj.file_type = remote.extension[:20]
            obj.file_size = remote.size
            obj.last_modified = remote.modified
            obj.web_url = remote.web_url[:1000]
            obj.is_missing = False
            obj.last_seen = now
            _apply_parsed(obj)

            if len(to_create) >= BATCH:
                IndexedFile.objects.bulk_create(to_create, batch_size=BATCH)
                result.created += len(to_create)
                to_create = []
            if len(to_update) >= BATCH:
                IndexedFile.objects.bulk_update(to_update, update_fields, batch_size=BATCH)
                result.updated += len(to_update)
                to_update = []
    except ConnectorError as exc:
        result.error = str(exc)
    except Exception as exc:  # keep the scan status accurate on unexpected failures
        logger.exception('Repository scan failed for %s', source.name)
        result.error = f'{type(exc).__name__}: {exc}'

    if to_create:
        IndexedFile.objects.bulk_create(to_create, batch_size=BATCH)
        result.created += len(to_create)
    if to_update:
        IndexedFile.objects.bulk_update(to_update, update_fields, batch_size=BATCH)
        result.updated += len(to_update)

    if not result.error:
        # Only mark files missing after a complete listing, never after a failed one.
        missing_ids = [f.pk for ext_id, f in existing.items() if ext_id not in seen and not f.is_missing]
        for i in range(0, len(missing_ids), BATCH):
            IndexedFile.objects.filter(pk__in=missing_ids[i:i + BATCH]).update(is_missing=True)
        result.missing = len(missing_ids)

    source.last_scan_at = now
    source.last_scan_status = 'Failed' if result.error else 'Success'
    source.last_scan_message = result.error or (
        f'{result.found} files found, {result.created} new, {result.updated} updated, '
        f'{result.missing} missing.')
    source.save(update_fields=['last_scan_at', 'last_scan_status', 'last_scan_message'])
    return result


# ---------------------------------------------------------------------------
# Metadata <-> file mapping
# ---------------------------------------------------------------------------
def _norm_key(value: str) -> str:
    value = (value or '').strip().upper()
    return (value.lstrip('0') or '0') if value.isdigit() else value


def _match(f: IndexedFile, idx: dict):
    """Return (sap_id or None, status, note) for one file."""
    by_name = idx['by_name'].get(f.file_name.lower()) or idx['by_name'].get(os.path.splitext(f.file_name)[0].lower())
    if by_name and len(by_name) == 1:
        return by_name[0], IndexedFile.STATUS_MATCHED, 'Matched on file name from SAP extract'

    number = normalize_document_number(f.parsed_number)
    if not number:
        return None, IndexedFile.STATUS_UNMATCHED, 'No document number in file name'

    candidates = idx['by_number'].get(number, [])
    if not candidates:
        return None, IndexedFile.STATUS_UNMATCHED, 'Document number not in SAP metadata'

    def narrow(rows, attr, value):
        if not value:
            return rows
        wanted = _norm_key(value)
        return [r for r in rows if _norm_key(r[attr]) == wanted]

    rows = narrow(candidates, 'document_type', f.parsed_type)
    rows = narrow(rows, 'document_part', f.parsed_part)
    rows = narrow(rows, 'document_version', f.parsed_version)
    has_key = any((f.parsed_type, f.parsed_part, f.parsed_version))

    if len(rows) == 1:
        note = 'Matched on document key' if has_key else 'Matched on document number'
        return rows[0]['id'], IndexedFile.STATUS_MATCHED, note
    if not rows:
        if len(candidates) == 1:
            return candidates[0]['id'], IndexedFile.STATUS_PARTIAL, \
                'Document number matched; type/part/version in file name differ from SAP'
        return None, IndexedFile.STATUS_AMBIGUOUS, \
            f'{len(candidates)} SAP records for this number, none with the same type/part/version'
    return None, IndexedFile.STATUS_AMBIGUOUS, f'{len(rows)} SAP records share this document key'


def run_mapping() -> dict:
    sap_rows = list(SapMetadata.objects.values(
        'id', 'normalized_number', 'document_type', 'document_part', 'document_version', 'file_name_hint'))
    idx = {'by_number': defaultdict(list), 'by_name': defaultdict(list)}
    for row in sap_rows:
        idx['by_number'][row['normalized_number']].append(row)
        hint = (row['file_name_hint'] or '').replace('\\', '/').rsplit('/', 1)[-1].lower()
        if hint:
            idx['by_name'][hint].append(row['id'])
            idx['by_name'][os.path.splitext(hint)[0]].append(row['id'])

    files = list(IndexedFile.objects.filter(is_missing=False).exclude(mapping_status=IndexedFile.STATUS_MANUAL))
    per_sap = defaultdict(list)
    for f in files:
        sap_id, status, note = _match(f, idx)
        f.sap_metadata_id = sap_id
        f.mapping_status = status
        f.mapping_note = note[:255]
        if sap_id:
            per_sap[sap_id].append(f)

    # Duplicates: several files for one SAP record, or identical file name + size in several places
    by_name_size = defaultdict(list)
    for f in files:
        by_name_size[(f.file_name.lower(), f.file_size)].append(f)
    dup_ids = {id(f) for group in per_sap.values() if len(group) > 1 for f in group}
    dup_ids |= {id(f) for group in by_name_size.values() if len(group) > 1 for f in group}
    for f in files:
        f.is_duplicate = id(f) in dup_ids

    with transaction.atomic():
        IndexedFile.objects.bulk_update(
            files, ['sap_metadata', 'mapping_status', 'mapping_note', 'is_duplicate'], batch_size=BATCH)
        IndexedFile.objects.filter(is_missing=True).update(is_duplicate=False)
        SapMetadata.objects.update(mapping_status=SapMetadata.STATUS_NO_FILE)
        single = [k for k, v in per_sap.items() if len(v) == 1]
        multi = [k for k, v in per_sap.items() if len(v) > 1]
        for i in range(0, len(single), BATCH):
            SapMetadata.objects.filter(pk__in=single[i:i + BATCH]).update(mapping_status=SapMetadata.STATUS_MATCHED)
        for i in range(0, len(multi), BATCH):
            SapMetadata.objects.filter(pk__in=multi[i:i + BATCH]).update(mapping_status=SapMetadata.STATUS_DUPLICATE)

    counts = defaultdict(int)
    for f in files:
        counts[f.mapping_status] += 1
    return {
        'files_processed': len(files),
        'by_status': dict(counts),
        'duplicate_files': len(dup_ids),
        'sap_records': len(sap_rows),
        'sap_without_file': len(sap_rows) - len(per_sap),
    }


# ---------------------------------------------------------------------------
# Publish to the search table
# ---------------------------------------------------------------------------
def _apply_to_document(doc: DrawingDocument, f: IndexedFile):
    sap = f.sap_metadata
    stem = os.path.splitext(f.file_name)[0]
    doc.file_name = f.file_name
    doc.file_path = f.display_path[:1000]
    doc.file_size = f.file_size
    doc.mapping_status = 'File Missing' if f.is_missing else f.mapping_status
    doc.sap_metadata = sap

    if f.mapping_status == IndexedFile.STATUS_MANUAL:
        return  # metadata was entered by the user during document addition
    if sap:
        doc.document = sap.document_number[:100]
        doc.drawing = sap.document_number[:100]
        doc.document_type = sap.document_type
        doc.document_part = sap.document_part
        doc.version = (sap.document_version or doc.version or '')[:20]
        doc.revision = sap.revision
        doc.plant = sap.plant
        doc.title = (sap.description or doc.title or stem)[:255]
        if sap.discipline:
            doc.discipline_code = sap.discipline[:50]
        if sap.functional_location:
            doc.functional_location = sap.functional_location[:100]
        if sap.created_by and not doc.user_id and not doc.user_name:
            doc.user_name = sap.created_by[:100]
        kv = dict(doc.annotations_kv or {}) if isinstance(doc.annotations_kv, dict) else {}
        for key, value in (('equipment', sap.equipment), ('plant', sap.plant), ('material', sap.material)):
            if value:
                kv[key] = value
        doc.annotations_kv = kv
    else:
        doc.document = (doc.document or f.parsed_number or stem)[:100]
        doc.drawing = (doc.drawing if doc.drawing and doc.drawing != 'N/A' else f.parsed_number or stem)[:100]
        doc.title = (doc.title or stem)[:255]
        doc.document_type = doc.document_type or f.parsed_type
        doc.document_part = doc.document_part or f.parsed_part
        if f.parsed_version and not doc.revision:
            doc.revision = f.parsed_version


def sync_documents() -> dict:
    created = updated = 0
    files = IndexedFile.objects.select_related('source', 'sap_metadata', 'drawing_document')
    with transaction.atomic():
        for f in files.iterator(chunk_size=BATCH):
            try:
                doc = f.drawing_document
            except DrawingDocument.DoesNotExist:
                doc = None
            if doc is None:
                if f.is_missing:
                    continue
                doc = DrawingDocument(origin='Repository', indexed_file=f, title='', document='')
                created += 1
            else:
                updated += 1
            _apply_to_document(doc, f)
            doc.save()
    return {'documents_created': created, 'documents_updated': updated}


def scan_and_map(sources=None, do_mapping: bool = True) -> dict:
    sources = list(sources) if sources is not None else list(RepositorySource.objects.filter(is_active=True))
    scans = [scan_source(s).as_dict() for s in sources]
    summary = {'scans': scans}
    if do_mapping:
        summary['mapping'] = run_mapping()
        summary['documents'] = sync_documents()
    return summary
