from django.core.management.base import BaseCommand
from django.utils import timezone

from api.services.reports import build_validation_workbook


class Command(BaseCommand):
    help = ('Write the Excel validation/mapping report: matched records, unmatched SAP metadata, files '
            'without metadata, duplicates, missing files and metadata completeness.')

    def add_arguments(self, parser):
        parser.add_argument('--output', default=None)

    def handle(self, *args, **opts):
        path = opts['output'] or f'drawing_metadata_validation_{timezone.now():%Y%m%d_%H%M}.xlsx'
        with open(path, 'wb') as out:
            out.write(build_validation_workbook().getvalue())
        self.stdout.write(self.style.SUCCESS(f'Validation report written to {path}'))
