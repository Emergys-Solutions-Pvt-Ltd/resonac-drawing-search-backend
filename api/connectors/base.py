"""
Common building blocks for File Repository Connectors.

A connector is the "mediator to access the file system" described in the
scope document (Logical Component #4). Every connector exposes the same
small interface so the indexer, the document-open endpoint and the
document-addition flow do not care whether files live on a Windows network
share, a shared OneDrive/SharePoint folder or a shared Google Drive folder.
"""
import os
from dataclasses import dataclass
from datetime import datetime
from typing import BinaryIO, Iterable, Iterator, Optional

DEFAULT_CHUNK_SIZE = 1024 * 1024  # 1 MiB

# Files that are never drawings/documents and should be ignored while scanning.
IGNORED_FILE_NAMES = {'thumbs.db', 'desktop.ini', '.ds_store'}
IGNORED_PREFIXES = ('~$', '.~lock', '._')


class ConnectorError(Exception):
    """Raised when a repository cannot be reached, authenticated or read."""


@dataclass
class RemoteFile:
    """A single file discovered in a repository."""

    external_id: str          # Stable identifier used to fetch the file again
    name: str                 # File name incl. extension
    relative_path: str        # Path relative to the repository root ("/" separated)
    size: int = 0
    modified: Optional[datetime] = None
    mime_type: str = ''
    web_url: str = ''         # Browser URL (OneDrive/Google Drive viewer) when available

    @property
    def extension(self) -> str:
        return os.path.splitext(self.name)[1].lower().lstrip('.')


class BaseConnector:
    """Interface every repository connector implements."""

    source_type = ''

    def __init__(self, location: str, config: Optional[dict] = None,
                 recursive: bool = True, extensions: Optional[Iterable[str]] = None):
        self.location = (location or '').strip()
        self.config = config or {}
        self.recursive = recursive
        self.extensions = {e.lower().lstrip('.') for e in (extensions or []) if e}

    # ---- helpers -------------------------------------------------------
    def accepts(self, file_name: str) -> bool:
        lower = file_name.lower()
        if lower in IGNORED_FILE_NAMES or lower.startswith(IGNORED_PREFIXES):
            return False
        if not self.extensions:
            return True
        return os.path.splitext(lower)[1].lstrip('.') in self.extensions

    # ---- interface -----------------------------------------------------
    def list_files(self) -> Iterator[RemoteFile]:
        """Yield every accepted file below the configured folder."""
        raise NotImplementedError

    def iter_content(self, external_id: str, chunk_size: int = DEFAULT_CHUNK_SIZE) -> Iterator[bytes]:
        """Stream the bytes of one file."""
        raise NotImplementedError

    def upload(self, file_name: str, fileobj: BinaryIO, size: int,
               subfolder: str = '') -> RemoteFile:
        """Store a new file in the repository. Never overwrites an existing file."""
        raise NotImplementedError

    def test_connection(self, sample: int = 5) -> dict:
        """Check that the folder is reachable and return a few sample files."""
        files = []
        for remote in self.list_files():
            files.append({'name': remote.name, 'path': remote.relative_path, 'size': remote.size})
            if len(files) >= sample:
                break
        return {'ok': True, 'sample_files': files}
