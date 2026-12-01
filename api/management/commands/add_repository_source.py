import json

from django.core.management.base import BaseCommand, CommandError

from api.connectors import ConnectorError, get_connector
from api.models import RepositorySource


class Command(BaseCommand):
    help = ('Create or update a repository source: a network share / local folder, a shared OneDrive or '
            'SharePoint folder, or a shared Google Drive folder.')

    def add_arguments(self, parser):
        parser.add_argument('--name', required=True)
        parser.add_argument('--type', required=True, choices=[c[0] for c in RepositorySource.SOURCE_TYPES],
                            dest='source_type')
        parser.add_argument('--location', required=True,
                            help='Folder path (UNC share, mapped drive or local folder), OneDrive/SharePoint '
                                 'sharing link, or Google Drive folder link/ID.')
        parser.add_argument('--config', default='{}', help='JSON with non-secret connector options.')
        parser.add_argument('--extensions', default='', help='Comma separated, e.g. dwg,pdf,tif,tiff,txt')
        parser.add_argument('--no-recursive', action='store_true')
        parser.add_argument('--upload-target', action='store_true',
                            help='Store newly added documents in this source.')
        parser.add_argument('--upload-subfolder', default='')
        parser.add_argument('--inactive', action='store_true')
        parser.add_argument('--test', action='store_true', help='Check the connection after saving.')

    def handle(self, *args, **opts):
        try:
            config = json.loads(opts['config'])
        except ValueError as exc:
            raise CommandError(f'--config is not valid JSON: {exc}')
        source, created = RepositorySource.objects.update_or_create(
            name=opts['name'],
            defaults=dict(
                source_type=opts['source_type'], location=opts['location'], config=config,
                allowed_extensions=opts['extensions'], recursive=not opts['no_recursive'],
                is_upload_target=opts['upload_target'], upload_subfolder=opts['upload_subfolder'],
                is_active=not opts['inactive'],
            ),
        )
        self.stdout.write(self.style.SUCCESS(f"{'Created' if created else 'Updated'} source: {source}"))
        if opts['test']:
            try:
                result = get_connector(source).test_connection()
            except ConnectorError as exc:
                raise CommandError(f'Connection failed: {exc}')
            self.stdout.write(self.style.SUCCESS('Connection OK. Sample files:'))
            for f in result['sample_files']:
                self.stdout.write(f"  {f['path']}  ({f['size']} bytes)")
