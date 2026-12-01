"""
File Repository Connectors.

Use :func:`get_connector` to obtain the right connector for a
:class:`api.models.RepositorySource`:

    local    -> LocalFolderConnector  (local folder, mapped drive, UNC share,
                                       or a OneDrive/Google Drive *synced* folder)
    onedrive -> OneDriveConnector     (shared OneDrive / SharePoint folder via Microsoft Graph)
    gdrive   -> GoogleDriveConnector  (shared Google Drive folder / Shared Drive via Drive API)
"""
from django.conf import settings

from .base import BaseConnector, ConnectorError, RemoteFile
from .google_drive import GoogleDriveConnector
from .local import LocalFolderConnector
from .onedrive import OneDriveConnector

CONNECTORS = {
    'local': LocalFolderConnector,
    'onedrive': OneDriveConnector,
    'gdrive': GoogleDriveConnector,
}


def get_connector(source, writable: bool = False) -> BaseConnector:
    """Build the connector configured by a RepositorySource row."""
    cls = CONNECTORS.get(source.source_type)
    if cls is None:
        raise ConnectorError(f'Unsupported repository type "{source.source_type}".')
    kwargs = dict(
        location=source.location,
        config=source.config or {},
        recursive=source.recursive,
        extensions=source.extension_list() or getattr(settings, 'REPOSITORY_ALLOWED_EXTENSIONS', []),
    )
    if cls is GoogleDriveConnector:
        kwargs['writable'] = writable or source.is_upload_target
    return cls(**kwargs)


__all__ = [
    'BaseConnector', 'ConnectorError', 'RemoteFile', 'get_connector',
    'LocalFolderConnector', 'OneDriveConnector', 'GoogleDriveConnector',
]
