"""
Part 1 validation outputs: summary figures and the Excel validation/mapping
report (matched records, unmatched SAP metadata, files without metadata,
duplicates/gaps and metadata completeness).
"""
from io import BytesIO

from django.db.models import Count
from django.utils import timezone
from openpyxl import Workbook
from openpyxl.styles import Font, PatternFill
from openpyxl.utils import get_column_letter

from ..models import IndexedFile, RepositorySource, SapMetadata

COMPLETENESS_FIELDS = ['description', 'revision', 'document_type', 'document_part', 'document_version',
                       'plant', 'equipment', 'material', 'functional_location', 'discipline',
                       'document_status', 'created_by']


def _active_files():
    return IndexedFile.objects.filter(is_missing=False)


def validation_summary() -> dict:
    files = _active_files()
    sap_total = SapMetadata.objects.count()
    status_counts = dict(files.values_list('mapping_status').annotate(n=Count('id')).values_list('mapping_status', 'n'))
    sap_status = dict(SapMetadata.objects.values_list('mapping_status').annotate(n=Count('id'))
                      .values_list('mapping_status', 'n'))
    completeness = {}
    for field in COMPLETENESS_FIELDS:
        filled = SapMetadata.objects.exclude(**{field: ''}).count()
        completeness[field] = {'filled': filled, 'percent': round(100 * filled / sap_total, 1) if sap_total else 0}
    return {
        'generated_at': timezone.now().isoformat(),
        'sources': [
            {'name': s.name, 'type': s.source_type, 'files': s.files.filter(is_missing=False).count(),
             'last_scan_at': s.last_scan_at, 'last_scan_status': s.last_scan_status}
            for s in RepositorySource.objects.all()
        ],
        'files_total': files.count(),
        'files_missing': IndexedFile.objects.filter(is_missing=True).count(),
        'files_by_mapping_status': status_counts,
        'files_by_type': dict(files.values_list('file_type').annotate(n=Count('id')).values_list('file_type', 'n')),
        'duplicate_files': files.filter(is_duplicate=True).count(),
        'sap_records_total': sap_total,
        'sap_by_mapping_status': sap_status,
        'sap_metadata_completeness': completeness,
    }


def _sheet(wb, title, headers, rows):
    ws = wb.create_sheet(title[:31])
    ws.append(headers)
    for cell in ws[1]:
        cell.font = Font(bold=True, color='FFFFFF')
        cell.fill = PatternFill('solid', fgColor='1F4E78')
    widths = [len(str(h)) for h in headers]
    for row in rows:
        row = ['' if v is None else (v.replace(tzinfo=None) if hasattr(v, 'tzinfo') and v.tzinfo else v)
               for v in row]
        ws.append(row)
        for i, v in enumerate(row):
            widths[i] = min(max(widths[i], len(str(v))), 60)
    for i, w in enumerate(widths, start=1):
        ws.column_dimensions[get_column_letter(i)].width = w + 2
    ws.freeze_panes = 'A2'
    if rows:
        ws.auto_filter.ref = ws.dimensions
    return ws


FILE_HEADERS = ['Source', 'File Name', 'Relative Path', 'Type', 'Size (bytes)', 'Last Modified',
                'Parsed Doc No.', 'Parsed Type', 'Parsed Part', 'Parsed Version', 'Mapping Status', 'Note',
                'SAP Doc No.', 'SAP Type', 'SAP Part', 'SAP Version', 'SAP Description', 'SAP Revision']


def _file_row(f):
    s = f.sap_metadata
    return [f.source.name, f.file_name, f.relative_path, f.file_type, f.file_size, f.last_modified,
            f.parsed_number, f.parsed_type, f.parsed_part, f.parsed_version, f.mapping_status, f.mapping_note,
            s.document_number if s else '', s.document_type if s else '', s.document_part if s else '',
            s.document_version if s else '', s.description if s else '', s.revision if s else '']


def build_validation_workbook() -> BytesIO:
    summary = validation_summary()
    wb = Workbook()
    ws = wb.active
    ws.title = 'Summary'
    lines = [
        ('Resonac Drawing Search - Metadata Validation Report', ''),
        ('Generated at', summary['generated_at']),
        ('', ''),
        ('Indexed files (present)', summary['files_total']),
        ('Indexed files missing from repository', summary['files_missing']),
        ('Duplicate files', summary['duplicate_files']),
        ('SAP metadata records', summary['sap_records_total']),
        ('', ''),
        ('Files by mapping status', ''),
    ]
    lines += [(f'  {k}', v) for k, v in sorted(summary['files_by_mapping_status'].items())]
    lines += [('', ''), ('SAP records by mapping status', '')]
    lines += [(f'  {k}', v) for k, v in sorted(summary['sap_by_mapping_status'].items())]
    lines += [('', ''), ('Files by type', '')]
    lines += [(f'  {k or "(none)"}', v) for k, v in sorted(summary['files_by_type'].items())]
    lines += [('', ''), ('Repository sources', '')]
    lines += [(f"  {s['name']} ({s['type']})", f"{s['files']} files, last scan: {s['last_scan_status'] or 'never'}")
              for s in summary['sources']]
    for row in lines:
        ws.append(list(row))
    ws['A1'].font = Font(bold=True, size=14)
    ws.column_dimensions['A'].width = 45
    ws.column_dimensions['B'].width = 40

    files = _active_files().select_related('source', 'sap_metadata')
    _sheet(wb, 'Matched', FILE_HEADERS, [_file_row(f) for f in files.filter(mapping_status='Matched')])
    _sheet(wb, 'Partial & Ambiguous', FILE_HEADERS,
           [_file_row(f) for f in files.filter(mapping_status__in=['Partial', 'Ambiguous'])])
    _sheet(wb, 'Files Without Metadata', FILE_HEADERS, [_file_row(f) for f in files.filter(mapping_status='Unmatched')])

    sap_headers = ['Doc No.', 'Type', 'Part', 'Version', 'Description', 'Revision', 'Plant', 'Equipment',
                   'Material', 'Functional Location', 'Discipline', 'Status', 'File Name (SAP)', 'Import Batch']
    _sheet(wb, 'Unmatched SAP Metadata', sap_headers, [
        [s.document_number, s.document_type, s.document_part, s.document_version, s.description, s.revision,
         s.plant, s.equipment, s.material, s.functional_location, s.discipline, s.document_status,
         s.file_name_hint, s.import_batch]
        for s in SapMetadata.objects.filter(mapping_status=SapMetadata.STATUS_NO_FILE)
    ])
    _sheet(wb, 'Duplicates', FILE_HEADERS, [_file_row(f) for f in files.filter(is_duplicate=True)
                                            .order_by('file_name', 'relative_path')])
    _sheet(wb, 'Missing Files', ['Source', 'File Name', 'Relative Path', 'Last Seen'], [
        [f.source.name, f.file_name, f.relative_path, f.last_seen]
        for f in IndexedFile.objects.filter(is_missing=True).select_related('source')
    ])
    total = summary['sap_records_total']
    _sheet(wb, 'Metadata Completeness', ['Field', 'Filled', 'Empty', 'Filled %'], [
        [field, data['filled'], total - data['filled'], data['percent']]
        for field, data in summary['sap_metadata_completeness'].items()
    ])

    out = BytesIO()
    wb.save(out)
    out.seek(0)
    return out
