import json

from django.core.management.base import BaseCommand, CommandError

from api.services.indexing import run_mapping, sync_documents
from api.services.sap_import import SapImportError, import_sap_metadata


class Command(BaseCommand):
    help = 'Import the SAP ECC metadata extract (Excel or CSV) and refresh metadata-to-file mapping.'

    def add_arguments(self, parser):
        parser.add_argument('file', help='Path to the .xlsx/.xls/.csv extract')
        parser.add_argument('--sheet', default=None, help='Excel sheet name (default: first sheet)')
        parser.add_argument('--batch', default=None, help='Label stored with the imported rows')
        parser.add_argument('--no-map', action='store_true')

    def handle(self, *args, **opts):
        try:
            result = import_sap_metadata(opts['file'], sheet=opts['sheet'], batch=opts['batch'])
        except (SapImportError, OSError) as exc:
            raise CommandError(str(exc))
        self.stdout.write(self.style.SUCCESS(
            f"Imported {result['rows']} rows: {result['created']} new, {result['updated']} updated, "
            f"{result['skipped_without_number']} skipped (no document number)."))
        self.stdout.write('Column mapping: ' + json.dumps(result['mapped_columns'], ensure_ascii=False))
        if result['unmapped_columns']:
            self.stdout.write('Kept as extra data: ' + ', '.join(result['unmapped_columns']))
        if not opts['no_map']:
            self.stdout.write('Mapping: ' + json.dumps(run_mapping()))
            self.stdout.write('Search records: ' + json.dumps(sync_documents()))
