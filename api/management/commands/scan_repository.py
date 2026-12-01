import json

from django.core.management.base import BaseCommand, CommandError

from api.models import RepositorySource
from api.services.indexing import scan_and_map


class Command(BaseCommand):
    help = ('Scan repository sources (network share / OneDrive / Google Drive), index the files, map them '
            'to SAP metadata and refresh the search records. Schedule this for periodic re-indexing.')

    def add_arguments(self, parser):
        parser.add_argument('--source', action='append', default=[],
                            help='Source name (repeatable). Default: all active sources.')
        parser.add_argument('--no-map', action='store_true', help='Only refresh the file index.')

    def handle(self, *args, **opts):
        if opts['source']:
            sources = list(RepositorySource.objects.filter(name__in=opts['source']))
            unknown = set(opts['source']) - {s.name for s in sources}
            if unknown:
                raise CommandError(f'Unknown source(s): {", ".join(sorted(unknown))}')
        else:
            sources = list(RepositorySource.objects.filter(is_active=True))
            if not sources:
                raise CommandError('No active repository sources. Add one with add_repository_source.')

        summary = scan_and_map(sources, do_mapping=not opts['no_map'])
        failed = False
        for scan in summary['scans']:
            if scan['error']:
                failed = True
                self.stderr.write(self.style.ERROR(f"{scan['source']}: {scan['error']}"))
            else:
                self.stdout.write(self.style.SUCCESS(
                    f"{scan['source']}: {scan['found']} files ({scan['created']} new, {scan['updated']} updated, "
                    f"{scan['missing']} missing)"))
        if 'mapping' in summary:
            self.stdout.write('Mapping: ' + json.dumps(summary['mapping']))
            self.stdout.write('Search records: ' + json.dumps(summary['documents']))
        if failed:
            raise CommandError('One or more sources failed to scan.')
