"""
Connector for shared Google Drive folders (My Drive folders shared with the
application, or Shared Drives) using the Google Drive v3 API.

Authentication options (checked in this order):
    1. Service account (recommended). Share the drawing folder with the
       service account e-mail, then set either
           GOOGLE_SERVICE_ACCOUNT_FILE=/path/to/key.json   or
           GOOGLE_SERVICE_ACCOUNT_JSON='{...key json...}'
       A source may use its own key with config = {"service_account_file": "..."}.
       For Google Workspace domain-wide delegation add
           config = {"impersonate_user": "drawings.owner@company.com"}
    2. API key (read-only, only for folders shared as "Anyone with the link"):
           GOOGLE_API_KEY=...   or   config = {"api_key": "..."}

``location`` is the folder link copied from Google Drive, e.g.
    https://drive.google.com/drive/folders/1AbCdEf...?usp=sharing
or just the folder ID.
"""
import io
import json
import mimetypes
import re
from datetime import datetime
from typing import BinaryIO, Iterator, Optional

from django.conf import settings

from .base import DEFAULT_CHUNK_SIZE, BaseConnector, ConnectorError, RemoteFile

FOLDER_MIME = 'application/vnd.google-apps.folder'
SHORTCUT_MIME = 'application/vnd.google-apps.shortcut'
GOOGLE_NATIVE_PREFIX = 'application/vnd.google-apps.'
LIST_FIELDS = ('nextPageToken, files(id, name, mimeType, size, modifiedTime, webViewLink, '
               'shortcutDetails(targetId, targetMimeType))')

_ID_PATTERNS = [
    re.compile(r'/folders/([A-Za-z0-9_-]{10,})'),
    re.compile(r'[?&]id=([A-Za-z0-9_-]{10,})'),
    re.compile(r'/d/([A-Za-z0-9_-]{10,})'),
]


def extract_folder_id(location: str) -> str:
    """Return the folder ID from a Google Drive URL, or the input if it is already an ID."""
    value = (location or '').strip()
    for pattern in _ID_PATTERNS:
        match = pattern.search(value)
        if match:
            return match.group(1)
    if re.fullmatch(r'[A-Za-z0-9_-]{10,}', value):
        return value
    raise ConnectorError('Google Drive location must be a folder link or a folder ID.')


def _parse_dt(value: Optional[str]) -> Optional[datetime]:
    if not value:
        return None
    try:
        return datetime.fromisoformat(value.replace('Z', '+00:00'))
    except ValueError:
        return None


def _q(value: str) -> str:
    """Escape a value for use inside a Drive query string literal."""
    return value.replace('\\', '\\\\').replace("'", "\\'")


class GoogleDriveConnector(BaseConnector):
    source_type = 'gdrive'

    def __init__(self, *args, service=None, writable: bool = False, **kwargs):
        super().__init__(*args, **kwargs)
        self.folder_id = extract_folder_id(self.location)
        self.writable = writable
        self._service = service

    # ---- client --------------------------------------------------------
    def _build_service(self):
        try:
            from googleapiclient.discovery import build
        except ImportError as exc:  # pragma: no cover - dependency missing
            raise ConnectorError('google-api-python-client is not installed.') from exc

        scopes = ['https://www.googleapis.com/auth/drive' if self.writable
                  else 'https://www.googleapis.com/auth/drive.readonly']
        key_file = self.config.get('service_account_file') or getattr(settings, 'GOOGLE_SERVICE_ACCOUNT_FILE', '')
        key_json = getattr(settings, 'GOOGLE_SERVICE_ACCOUNT_JSON', '')
        api_key = self.config.get('api_key') or getattr(settings, 'GOOGLE_API_KEY', '')

        if key_file or key_json:
            from google.oauth2 import service_account
            try:
                if key_file:
                    creds = service_account.Credentials.from_service_account_file(key_file, scopes=scopes)
                else:
                    creds = service_account.Credentials.from_service_account_info(json.loads(key_json), scopes=scopes)
            except (OSError, ValueError) as exc:
                raise ConnectorError(f'Invalid Google service account credentials: {exc}') from exc
            subject = self.config.get('impersonate_user')
            if subject:
                creds = creds.with_subject(subject)
            return build('drive', 'v3', credentials=creds, cache_discovery=False)
        if api_key:
            if self.writable:
                raise ConnectorError('An API key is read-only; uploads need a service account.')
            return build('drive', 'v3', developerKey=api_key, cache_discovery=False)
        raise ConnectorError(
            'Google Drive credentials are not configured. Set GOOGLE_SERVICE_ACCOUNT_FILE, '
            'GOOGLE_SERVICE_ACCOUNT_JSON or GOOGLE_API_KEY.'
        )

    @property
    def service(self):
        if self._service is None:
            self._service = self._build_service()
        return self._service

    def _execute(self, request):
        try:
            from googleapiclient.errors import HttpError
        except ImportError:  # pragma: no cover
            HttpError = Exception
        try:
            return request.execute(num_retries=3)
        except HttpError as exc:
            status = getattr(getattr(exc, 'resp', None), 'status', '')
            if str(status) == '404':
                raise ConnectorError('Google Drive folder/file not found, or it is not shared with the '
                                     'service account.') from exc
            if str(status) in ('401', '403'):
                raise ConnectorError('Access to the Google Drive folder was denied. Share the folder with '
                                     'the service account e-mail.') from exc
            raise ConnectorError(f'Google Drive API error: {exc}') from exc

    # ---- interface -----------------------------------------------------
    def _children(self, folder_id: str):
        token = None
        while True:
            resp = self._execute(self.service.files().list(
                q=f"'{_q(folder_id)}' in parents and trashed = false",
                fields=LIST_FIELDS,
                pageSize=1000,
                pageToken=token,
                supportsAllDrives=True,
                includeItemsFromAllDrives=True,
            ))
            yield from resp.get('files', [])
            token = resp.get('nextPageToken')
            if not token:
                break

    def list_files(self) -> Iterator[RemoteFile]:
        root = self._execute(self.service.files().get(
            fileId=self.folder_id, fields='id, name, mimeType', supportsAllDrives=True))
        if root.get('mimeType') != FOLDER_MIME:
            raise ConnectorError('The Google Drive location points to a file, not a folder.')

        visited = set()
        stack = [(self.folder_id, '')]
        while stack:
            folder_id, prefix = stack.pop()
            if folder_id in visited:  # shortcuts can create cycles
                continue
            visited.add(folder_id)
            for item in self._children(folder_id):
                mime = item.get('mimeType', '')
                file_id = item['id']
                if mime == SHORTCUT_MIME:
                    details = item.get('shortcutDetails') or {}
                    file_id = details.get('targetId', file_id)
                    mime = details.get('targetMimeType', '')
                rel = f"{prefix}{item['name']}"
                if mime == FOLDER_MIME:
                    if self.recursive:
                        stack.append((file_id, rel + '/'))
                    continue
                # Native Google Docs/Sheets have no binary content to index as drawings.
                if mime.startswith(GOOGLE_NATIVE_PREFIX) or not self.accepts(item['name']):
                    continue
                yield RemoteFile(
                    external_id=file_id,
                    name=item['name'],
                    relative_path=rel,
                    size=int(item.get('size') or 0),
                    modified=_parse_dt(item.get('modifiedTime')),
                    mime_type=mime,
                    web_url=item.get('webViewLink', ''),
                )

    def iter_content(self, external_id: str, chunk_size: int = DEFAULT_CHUNK_SIZE) -> Iterator[bytes]:
        from googleapiclient.http import MediaIoBaseDownload

        request = self.service.files().get_media(fileId=external_id, supportsAllDrives=True)
        buffer = io.BytesIO()
        downloader = MediaIoBaseDownload(buffer, request, chunksize=max(chunk_size, 256 * 1024))
        done = False
        while not done:
            try:
                _, done = downloader.next_chunk(num_retries=3)
            except Exception as exc:  # googleapiclient raises HttpError
                raise ConnectorError(f'Could not download file from Google Drive: {exc}') from exc
            data = buffer.getvalue()
            if data:
                yield data
            buffer.seek(0)
            buffer.truncate(0)

    def _ensure_folder(self, parent_id: str, subfolder: str) -> str:
        for segment in [s for s in subfolder.replace('\\', '/').split('/') if s]:
            found = self._execute(self.service.files().list(
                q=(f"'{_q(parent_id)}' in parents and name = '{_q(segment)}' "
                   f"and mimeType = '{FOLDER_MIME}' and trashed = false"),
                fields='files(id)', supportsAllDrives=True, includeItemsFromAllDrives=True,
            )).get('files', [])
            if found:
                parent_id = found[0]['id']
            else:
                parent_id = self._execute(self.service.files().create(
                    body={'name': segment, 'mimeType': FOLDER_MIME, 'parents': [parent_id]},
                    fields='id', supportsAllDrives=True,
                ))['id']
        return parent_id

    def upload(self, file_name: str, fileobj: BinaryIO, size: int, subfolder: str = '') -> RemoteFile:
        from googleapiclient.http import MediaIoBaseUpload

        parent_id = self._ensure_folder(self.folder_id, subfolder) if subfolder else self.folder_id
        mime = mimetypes.guess_type(file_name)[0] or 'application/octet-stream'
        media = MediaIoBaseUpload(fileobj, mimetype=mime, chunksize=8 * 1024 * 1024, resumable=True)
        item = self._execute(self.service.files().create(
            body={'name': file_name, 'parents': [parent_id]},
            media_body=media,
            fields='id, name, mimeType, size, modifiedTime, webViewLink',
            supportsAllDrives=True,
        ))
        rel = f"{subfolder.strip('/')}/{item['name']}" if subfolder else item['name']
        return RemoteFile(
            external_id=item['id'],
            name=item['name'],
            relative_path=rel,
            size=int(item.get('size') or size),
            modified=_parse_dt(item.get('modifiedTime')),
            mime_type=item.get('mimeType', mime),
            web_url=item.get('webViewLink', ''),
        )
