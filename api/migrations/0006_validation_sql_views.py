"""
SQL views for Part 1 validation (usable directly from SSMS / Excel / Power BI).
Plain ANSI SQL so the same statements work on SQLite (dev) and SQL Server (deployment).
"""
from django.db import migrations

VIEWS = {
    'vw_file_mapping': """
        SELECT f.id AS file_id, s.name AS source_name, s.source_type, f.file_name, f.relative_path,
               f.file_type, f.file_size, f.last_modified, f.parsed_number, f.parsed_type, f.parsed_part,
               f.parsed_version, f.mapping_status, f.mapping_note, f.is_duplicate,
               m.document_number AS sap_document_number, m.document_type AS sap_document_type,
               m.document_part AS sap_document_part, m.document_version AS sap_document_version,
               m.description AS sap_description, m.revision AS sap_revision, m.plant AS sap_plant
        FROM api_indexedfile f
        JOIN api_repositorysource s ON s.id = f.source_id
        LEFT JOIN api_sapmetadata m ON m.id = f.sap_metadata_id
        WHERE f.is_missing = 0
    """,
    'vw_matched_documents': """
        SELECT * FROM vw_file_mapping WHERE mapping_status IN ('Matched', 'Manual')
    """,
    'vw_files_without_metadata': """
        SELECT * FROM vw_file_mapping WHERE mapping_status IN ('Unmatched', 'Ambiguous', 'Partial')
    """,
    'vw_unmatched_sap_metadata': """
        SELECT id AS sap_id, document_number, document_type, document_part, document_version, description,
               revision, plant, equipment, material, file_name_hint, import_batch
        FROM api_sapmetadata WHERE mapping_status = 'No File'
    """,
    'vw_duplicate_files': """
        SELECT * FROM vw_file_mapping WHERE is_duplicate = 1
    """,
    'vw_mapping_summary': """
        SELECT 'FILE' AS record_kind, mapping_status, COUNT(*) AS record_count
        FROM api_indexedfile WHERE is_missing = 0 GROUP BY mapping_status
        UNION ALL
        SELECT 'SAP' AS record_kind, mapping_status, COUNT(*) AS record_count
        FROM api_sapmetadata GROUP BY mapping_status
    """,
}

# Dependent views must be dropped first
DROP_ORDER = ['vw_mapping_summary', 'vw_duplicate_files', 'vw_unmatched_sap_metadata',
              'vw_files_without_metadata', 'vw_matched_documents', 'vw_file_mapping']


class Migration(migrations.Migration):

    dependencies = [
        ('api', '0005_repository_sources_sap_metadata'),
    ]

    operations = [
        migrations.RunSQL(
            sql=[f'CREATE VIEW {name} AS {body}' for name, body in VIEWS.items()],
            reverse_sql=[f'DROP VIEW {name}' for name in DROP_ORDER],
        ),
    ]
