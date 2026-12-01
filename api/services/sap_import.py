"""
Import the one-time SAP ECC metadata extract (Excel or CSV) into SapMetadata.

Column headers are matched case-insensitively against both SAP technical
names (DOKNR, DOKAR, ...) and common business labels ("Document Number",
...). Add or override aliases with the ``SAP_COLUMN_ALIASES`` setting.
Columns that do not map to a field are kept in ``SapMetadata.extra`` so no
information from the extract is lost.
"""
import io
import os
import re
from typing import BinaryIO, Optional, Union

import pandas as pd
from django.conf import settings
from django.db import transaction
from django.utils import timezone

from ..models import SapMetadata, normalize_document_number

COLUMN_ALIASES = {
    'document_number': ['doknr', 'document number', 'document no', 'document', 'doc number', 'doc no',
                        'drawing number', 'drawing no', 'document num'],
    'document_type': ['dokar', 'document type', 'doc type', 'type'],
    'document_part': ['doktl', 'document part', 'doc part', 'part'],
    'document_version': ['dokvr', 'document version', 'doc version', 'version'],
    'description': ['dktxt', 'description', 'document description', 'short text', 'title'],
    'revision': ['revision', 'revision level', 'revision number', 'revlv', 'rev', 'rev no', 'aennr',
                 'change number'],
    'plant': ['werks', 'plant'],
    'equipment': ['equnr', 'equipment', 'equipment number', 'equipment no'],
    'material': ['matnr', 'material', 'material number', 'material no'],
    'functional_location': ['tplnr', 'functional location', 'func loc', 'functional loc'],
    'discipline': ['labor', 'discipline', 'discipline code', 'lab office', 'lab/office',
                   'laboratory design office'],
    'document_status': ['dokst', 'document status', 'status'],
    'created_by': ['dwnam', 'user', 'created by', 'author', 'user name'],
    'file_name_hint': ['filep', 'file name', 'filename', 'original', 'original file', 'file', 'file path',
                       'application file'],
}

KEY_FIELDS = ('document_number', 'document_type', 'document_part', 'document_version')
DATA_FIELDS = [f for f in COLUMN_ALIASES if f not in KEY_FIELDS]
CSV_ENCODINGS = ('utf-8-sig', 'cp932', 'cp1252', 'latin-1')  # cp932 for Japanese SAP exports


class SapImportError(Exception):
    pass


def _norm_header(value) -> str:
    text = str(value).strip().lower()
    text = re.sub(r'[\s_\-./]+', ' ', text)
    return re.sub(r'[^a-z0-9 ]', '', text).strip()


def resolve_columns(headers) -> dict:
    """Map model field -> source column name."""
    aliases = {k: list(v) for k, v in COLUMN_ALIASES.items()}
    for field, extra in (getattr(settings, 'SAP_COLUMN_ALIASES', None) or {}).items():
        aliases.setdefault(field, [])
        aliases[field] = [_norm_header(a) for a in extra] + aliases[field]

    normalized = {_norm_header(h): h for h in headers}
    mapping = {}
    used = set()
    for field, names in aliases.items():
        for alias in names:
            col = normalized.get(_norm_header(alias))
            if col is not None and col not in used:
                mapping[field] = col
                used.add(col)
                break
    return mapping


def _clean(value) -> str:
    if value is None:
        return ''
    text = str(value).strip()
    if text.lower() in ('nan', 'none', 'nat'):
        return ''
    if re.fullmatch(r'\d+\.0', text):  # Excel turned an ID into a float
        text = text[:-2]
    return text


def read_table(source: Union[str, BinaryIO], file_name: str, sheet: Optional[str] = None) -> pd.DataFrame:
    ext = os.path.splitext(str(file_name))[1].lower()
    if ext not in ('.xlsx', '.xlsm', '.xls', '.csv', '.txt'):
        raise SapImportError('SAP metadata must be an Excel (.xlsx/.xls) or CSV file.')
    if isinstance(source, (str, os.PathLike)):
        with open(source, 'rb') as handle:
            raw = handle.read()
    else:
        if hasattr(source, 'seek'):
            source.seek(0)
        raw = source.read()

    if ext in ('.xlsx', '.xlsm', '.xls'):
        return pd.read_excel(io.BytesIO(raw), sheet_name=sheet or 0, dtype=str).fillna('')
    for enc in CSV_ENCODINGS:
        try:
            text = raw.decode(enc)
        except UnicodeDecodeError:
            continue
        # sep=None sniffs comma / semicolon / tab separated SAP downloads
        return pd.read_csv(io.StringIO(text), dtype=str, sep=None, engine='python').fillna('')
    raise SapImportError('Could not decode the CSV file (tried UTF-8, CP932, CP1252).')


def import_sap_metadata(source: Union[str, BinaryIO], file_name: Optional[str] = None,
                        sheet: Optional[str] = None, batch: Optional[str] = None) -> dict:
    file_name = file_name or (source if isinstance(source, str) else getattr(source, 'name', 'upload.xlsx'))
    df = read_table(source, file_name, sheet)
    columns = resolve_columns(df.columns)
    if 'document_number' not in columns:
        raise SapImportError(
            'Document Number column not found. Expected one of: '
            + ', '.join(COLUMN_ALIASES['document_number']).upper())

    batch = batch or f"{os.path.basename(str(file_name))} @ {timezone.now():%Y-%m-%d %H:%M}"
    mapped_cols = set(columns.values())
    extra_cols = [c for c in df.columns if c not in mapped_cols]

    existing = {
        (o.document_number, o.document_type, o.document_part, o.document_version): o
        for o in SapMetadata.objects.all()
    }
    to_create, to_update, seen = {}, {}, set()
    skipped = duplicates_in_file = 0

    for record in df.to_dict('records'):
        values = {field: _clean(record.get(col)) for field, col in columns.items()}
        number = values.get('document_number', '')
        if not number:
            skipped += 1
            continue
        key = tuple(values.get(f, '') for f in KEY_FIELDS)
        if key in seen:
            duplicates_in_file += 1
        seen.add(key)
        extra = {str(c): _clean(record.get(c)) for c in extra_cols if _clean(record.get(c))}

        obj = existing.get(key) or to_create.get(key)
        if obj is None:
            obj = SapMetadata(**dict(zip(KEY_FIELDS, key)))
            to_create[key] = obj
        elif obj.pk:
            to_update[key] = obj
        for field in DATA_FIELDS:
            if field in values:
                setattr(obj, field, values[field][:SapMetadata._meta.get_field(field).max_length])
        obj.extra = extra
        obj.import_batch = batch[:100]
        obj.normalized_number = normalize_document_number(number)  # bulk ops skip save()

    with transaction.atomic():
        SapMetadata.objects.bulk_create(list(to_create.values()), batch_size=500)
        if to_update:
            SapMetadata.objects.bulk_update(
                list(to_update.values()), DATA_FIELDS + ['extra', 'import_batch', 'normalized_number'],
                batch_size=500)

    return {
        'batch': batch,
        'rows': len(df),
        'created': len(to_create),
        'updated': len(to_update),
        'skipped_without_number': skipped,
        'duplicate_keys_in_file': duplicates_in_file,
        'mapped_columns': columns,
        'unmapped_columns': [str(c) for c in extra_cols],
    }
