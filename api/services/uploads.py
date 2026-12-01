"""
Document addition (Part 2): store a newly added file in the agreed repository
folder (network share, OneDrive or Google Drive) and keep only a reference
to it, so the new document is searchable like every indexed drawing.
"""
import os

from django.conf import settings
from django.utils import timezone

from ..connectors import ConnectorError, get_connector
from ..models import DrawingDocument, IndexedFile, RepositorySource


class UploadValidationError(Exception):
    pass


def allowed_upload_extensions():
    return getattr(settings, 'ALLOWED_UPLOAD_EXTENSIONS', None) or getattr(settings, 'REPOSITORY_ALLOWED_EXTENSIONS', [])


def validate_upload(uploaded_file):
    ext = os.path.splitext(uploaded_file.name)[1].lower().lstrip('.')
    allowed = allowed_upload_extensions()
    if allowed and ext not in allowed:
        raise UploadValidationError(
            f'File type ".{ext}" is not accepted. Allowed: {", ".join("." + e for e in allowed)}')
    max_mb = getattr(settings, 'MAX_UPLOAD_SIZE_MB', 0)
    if max_mb and uploaded_file.size > max_mb * 1024 * 1024:
        raise UploadValidationError(f'File is larger than the {max_mb} MB limit.')


def upload_target():
    return RepositorySource.objects.filter(is_upload_target=True, is_active=True).first()


def store_in_repository(doc: DrawingDocument, uploaded_file, source: RepositorySource) -> IndexedFile:
    """Upload the file to the repository and link the document to it."""
    connector = get_connector(source, writable=True)
    try:
        uploaded_file.seek(0)
    except (AttributeError, OSError):
        pass
    remote = connector.upload(uploaded_file.name, uploaded_file, uploaded_file.size,
                              subfolder=source.upload_subfolder)
    indexed = IndexedFile.objects.create(
        source=source,
        external_id=remote.external_id,
        file_name=remote.name[:255],
        relative_path=remote.relative_path[:1000],
        file_type=remote.extension[:20],
        file_size=remote.size,
        last_modified=remote.modified or timezone.now(),
        web_url=remote.web_url[:1000],
        parsed_number=doc.document[:100],
        parsed_version=(doc.revision or '')[:20],
        mapping_status=IndexedFile.STATUS_MANUAL,
        mapping_note='Metadata entered during document addition',
        last_seen=timezone.now(),
    )
    doc.indexed_file = indexed
    doc.file_name = remote.name
    doc.file_path = indexed.display_path[:1000]
    doc.file_size = remote.size
    doc.mapping_status = IndexedFile.STATUS_MANUAL
    doc.origin = 'Upload'
    doc.save()
    return indexed


__all__ = ['ConnectorError', 'UploadValidationError', 'validate_upload', 'upload_target', 'store_in_repository']
