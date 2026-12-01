"""
Connector for folders reachable through the operating system:
local folders, mapped network drives (e.g. ``Z:\\Drawings``) and UNC
shares (e.g. ``\\\\fileserver\\engineering\\drawings``).

The OneDrive / Google Drive desktop sync clients also expose shared folders
as normal local paths, so a synced folder can be indexed with this
connector as well when API access is not available.
"""
import os
import shutil
from datetime import datetime, timezone
from pathlib import Path
from typing import BinaryIO, Iterator

from .base import DEFAULT_CHUNK_SIZE, BaseConnector, ConnectorError, RemoteFile


class LocalFolderConnector(BaseConnector):
    source_type = 'local'

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        if not self.location:
            raise ConnectorError('A folder path is required for a local / network share source.')
        self.root = Path(os.path.expandvars(os.path.expanduser(self.location)))

    def _ensure_root(self):
        if not self.root.is_dir():
            raise ConnectorError(
                f'Folder "{self.root}" is not reachable. Check the path and that the service '
                f'account running the application has read access to the share.'
            )

    def _resolve(self, relative_path: str) -> Path:
        """Resolve a stored relative path, refusing anything outside the root."""
        root = self.root.resolve()
        candidate = (root / relative_path).resolve()
        if candidate != root and root not in candidate.parents:
            raise ConnectorError('Requested file is outside the repository folder.')
        return candidate

    def list_files(self) -> Iterator[RemoteFile]:
        self._ensure_root()
        root = self.root

        def on_error(err):  # keep scanning when a sub folder is not readable
            pass

        walker = os.walk(root, onerror=on_error) if self.recursive else [(str(root), [], os.listdir(root))]
        for dirpath, dirnames, filenames in walker:
            # Skip hidden/system folders such as $RECYCLE.BIN or .git
            dirnames[:] = [d for d in dirnames if not d.startswith(('.', '$', '~'))]
            for name in filenames:
                if not self.accepts(name):
                    continue
                full = Path(dirpath) / name
                try:
                    stat = full.stat()
                except OSError:
                    continue
                if not full.is_file():
                    continue
                rel = full.relative_to(root).as_posix()
                yield RemoteFile(
                    external_id=rel,
                    name=name,
                    relative_path=rel,
                    size=stat.st_size,
                    modified=datetime.fromtimestamp(stat.st_mtime, tz=timezone.utc),
                )

    def iter_content(self, external_id: str, chunk_size: int = DEFAULT_CHUNK_SIZE) -> Iterator[bytes]:
        path = self._resolve(external_id)
        if not path.is_file():
            raise ConnectorError(f'File "{external_id}" no longer exists in the repository.')
        with open(path, 'rb') as handle:
            while True:
                chunk = handle.read(chunk_size)
                if not chunk:
                    break
                yield chunk

    def full_path(self, relative_path: str) -> str:
        return str(self.root / Path(relative_path))

    def upload(self, file_name: str, fileobj: BinaryIO, size: int, subfolder: str = '') -> RemoteFile:
        self._ensure_root()
        target_dir = self._resolve(subfolder) if subfolder else self.root
        target_dir.mkdir(parents=True, exist_ok=True)

        # Never overwrite an existing repository file: add a numeric suffix instead.
        stem, ext = os.path.splitext(os.path.basename(file_name))
        target = target_dir / f'{stem}{ext}'
        counter = 1
        while target.exists():
            target = target_dir / f'{stem} ({counter}){ext}'
            counter += 1

        with open(target, 'xb') as out:
            shutil.copyfileobj(fileobj, out, DEFAULT_CHUNK_SIZE)

        stat = target.stat()
        rel = target.resolve().relative_to(self.root.resolve()).as_posix()
        return RemoteFile(
            external_id=rel,
            name=target.name,
            relative_path=rel,
            size=stat.st_size,
            modified=datetime.fromtimestamp(stat.st_mtime, tz=timezone.utc),
        )
