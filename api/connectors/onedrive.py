"""
Connector for shared OneDrive / SharePoint document-library folders using
Microsoft Graph.

Authentication (app-only, recommended for a server application):
    An Entra ID app registration with the *application* permission
    ``Files.Read.All`` (or ``Files.ReadWrite.All`` when the source is also the
    upload target for new documents) and admin consent.
    Credentials come from settings / environment variables:
        ONEDRIVE_TENANT_ID, ONEDRIVE_CLIENT_ID, ONEDRIVE_CLIENT_SECRET
    A source can point at a different secret with
        config = {"client_secret_env": "MY_OTHER_SECRET_VAR"}
    For quick tests a pre-issued token can be supplied with ONEDRIVE_ACCESS_TOKEN.

Ways to point a source at a folder (``location`` + optional ``config``):
    1. A sharing link copied from OneDrive/SharePoint ("Copy link"):
           location = "https://contoso.sharepoint.com/:f:/s/Eng/EaBc...."
    2. A drive and a path inside it:
           location = "/Drawings/Plant A",  config = {"drive_id": "b!xyz..."}
    3. A user's OneDrive and a path:
           location = "/Shared Drawings",   config = {"user": "eng.admin@contoso.com"}
    4. A SharePoint site's default library and a path:
           location = "/Drawings",          config = {"site_id": "contoso.sharepoint.com,guid,guid"}
"""
import base64
import os
import time
from datetime import datetime
from typing import BinaryIO, Iterator, Optional
from urllib.parse import quote

import requests
from django.conf import settings

from .base import DEFAULT_CHUNK_SIZE, BaseConnector, ConnectorError, RemoteFile

GRAPH_ROOT = 'https://graph.microsoft.com/v1.0'
LOGIN_URL = 'https://login.microsoftonline.com/{tenant}/oauth2/v2.0/token'
SIMPLE_UPLOAD_LIMIT = 4 * 1024 * 1024
UPLOAD_CHUNK = 320 * 1024 * 16  # must be a multiple of 320 KiB
LIST_FIELDS = 'id,name,size,file,folder,lastModifiedDateTime,webUrl,parentReference,remoteItem'


def encode_sharing_url(url: str) -> str:
    """Convert a sharing URL to the Graph ``/shares/{id}`` token format."""
    encoded = base64.urlsafe_b64encode(url.strip().encode('utf-8')).decode('ascii').rstrip('=')
    return f'u!{encoded}'


def _parse_dt(value: Optional[str]) -> Optional[datetime]:
    if not value:
        return None
    try:
        return datetime.fromisoformat(value.replace('Z', '+00:00'))
    except ValueError:
        return None


class OneDriveConnector(BaseConnector):
    source_type = 'onedrive'

    def __init__(self, *args, session: Optional[requests.Session] = None, **kwargs):
        super().__init__(*args, **kwargs)
        self.session = session or requests.Session()
        self._token: Optional[str] = None
        self._token_expiry = 0.0
        self._root: Optional[tuple] = None

    # ---- authentication ------------------------------------------------
    def _setting(self, key: str, default: str = '') -> str:
        return self.config.get(key.lower().replace('onedrive_', '')) or getattr(settings, key, '') or default

    def _access_token(self) -> str:
        static_token = self.config.get('access_token') or getattr(settings, 'ONEDRIVE_ACCESS_TOKEN', '')
        if static_token:
            return static_token
        if self._token and time.time() < self._token_expiry - 60:
            return self._token

        tenant = self._setting('ONEDRIVE_TENANT_ID')
        client_id = self._setting('ONEDRIVE_CLIENT_ID')
        secret_env = self.config.get('client_secret_env')
        secret = os.environ.get(secret_env, '') if secret_env else getattr(settings, 'ONEDRIVE_CLIENT_SECRET', '')
        if not (tenant and client_id and secret):
            raise ConnectorError(
                'OneDrive credentials are not configured. Set ONEDRIVE_TENANT_ID, '
                'ONEDRIVE_CLIENT_ID and ONEDRIVE_CLIENT_SECRET.'
            )
        resp = self.session.post(LOGIN_URL.format(tenant=tenant), data={
            'grant_type': 'client_credentials',
            'client_id': client_id,
            'client_secret': secret,
            'scope': 'https://graph.microsoft.com/.default',
        }, timeout=30)
        if resp.status_code != 200:
            raise ConnectorError(f'OneDrive authentication failed ({resp.status_code}): {resp.text[:300]}')
        payload = resp.json()
        self._token = payload['access_token']
        self._token_expiry = time.time() + int(payload.get('expires_in', 3600))
        return self._token

    # ---- HTTP helpers --------------------------------------------------
    def _request(self, method: str, url: str, retries: int = 4, **kwargs) -> requests.Response:
        if not url.startswith('http'):
            url = GRAPH_ROOT + url
        headers = kwargs.pop('headers', {})
        headers.setdefault('Authorization', f'Bearer {self._access_token()}')
        timeout = kwargs.pop('timeout', 60)
        for attempt in range(retries + 1):
            if attempt and hasattr(kwargs.get('data'), 'seek'):
                kwargs['data'].seek(0)
            resp = self.session.request(method, url, headers=headers, timeout=timeout, **kwargs)
            if resp.status_code in (429, 503, 504) and attempt < retries:
                time.sleep(min(int(resp.headers.get('Retry-After', 2 ** attempt)), 30))
                continue
            return resp
        return resp

    def _get_json(self, url: str, **kwargs) -> dict:
        resp = self._request('GET', url, **kwargs)
        if resp.status_code == 404:
            raise ConnectorError('OneDrive folder or file was not found, or the app has no access to it.')
        if resp.status_code in (401, 403):
            raise ConnectorError(
                'Access to the OneDrive/SharePoint folder was denied. Grant the app registration '
                'Files.Read.All (or Files.ReadWrite.All for uploads) with admin consent.'
            )
        if resp.status_code >= 400:
            raise ConnectorError(f'Microsoft Graph error {resp.status_code}: {resp.text[:300]}')
        return resp.json()

    # ---- folder resolution --------------------------------------------
    def _item_ref(self, item: dict) -> tuple:
        remote = item.get('remoteItem')
        if remote:  # "Shared with me" shortcut -> the real item lives in another drive
            return remote['parentReference']['driveId'], remote['id']
        return item['parentReference']['driveId'], item['id']

    def _resolve_root(self) -> tuple:
        if self._root:
            return self._root
        loc = self.location
        path = loc.strip('/')
        select = {'$select': LIST_FIELDS}
        if loc.lower().startswith('http'):
            item = self._get_json(f'/shares/{encode_sharing_url(loc)}/driveItem', params=select,
                                  headers={'Prefer': 'redirect=resolveSharingLink'})
        elif self.config.get('drive_id'):
            base = f"/drives/{self.config['drive_id']}"
            item = self._get_json(f'{base}/root:/{quote(path)}' if path else f'{base}/root', params=select)
        elif self.config.get('user'):
            base = f"/users/{quote(self.config['user'])}/drive"
            item = self._get_json(f'{base}/root:/{quote(path)}' if path else f'{base}/root', params=select)
        elif self.config.get('site_id'):
            base = f"/sites/{self.config['site_id']}/drive"
            item = self._get_json(f'{base}/root:/{quote(path)}' if path else f'{base}/root', params=select)
        else:
            raise ConnectorError(
                'OneDrive location must be a sharing link, or config must include one of '
                '"drive_id", "user" or "site_id".'
            )
        if 'parentReference' not in item and 'remoteItem' not in item:
            raise ConnectorError('Could not determine the OneDrive drive for this folder.')
        drive_id = (item.get('remoteItem') or item)['parentReference']['driveId']
        item_id = (item.get('remoteItem') or item)['id']
        if 'folder' not in item and 'folder' not in (item.get('remoteItem') or {}):
            raise ConnectorError('The OneDrive location points to a file, not a folder.')
        self._root = (drive_id, item_id)
        return self._root

    # ---- interface -----------------------------------------------------
    def list_files(self) -> Iterator[RemoteFile]:
        drive_id, root_id = self._resolve_root()
        stack = [(drive_id, root_id, '')]
        while stack:
            d_id, folder_id, prefix = stack.pop()
            url = f'/drives/{d_id}/items/{folder_id}/children'
            params = {'$select': LIST_FIELDS, '$top': 999}
            while url:
                data = self._get_json(url, params=params)
                params = None  # nextLink already carries the query
                for item in data.get('value', []):
                    target = item.get('remoteItem') or item
                    rel = f"{prefix}{item['name']}"
                    if 'folder' in target:
                        if self.recursive:
                            t_drive, t_id = self._item_ref(item) if 'remoteItem' in item else (d_id, item['id'])
                            stack.append((t_drive, t_id, rel + '/'))
                        continue
                    if 'file' not in target or not self.accepts(item['name']):
                        continue
                    t_drive, t_id = self._item_ref(item) if 'remoteItem' in item else (d_id, item['id'])
                    yield RemoteFile(
                        external_id=f'{t_drive}|{t_id}',
                        name=item['name'],
                        relative_path=rel,
                        size=int(target.get('size') or 0),
                        modified=_parse_dt(target.get('lastModifiedDateTime')),
                        mime_type=(target.get('file') or {}).get('mimeType', ''),
                        web_url=item.get('webUrl', ''),
                    )
                url = data.get('@odata.nextLink')

    @staticmethod
    def _split_id(external_id: str) -> tuple:
        if '|' not in external_id:
            raise ConnectorError('Invalid OneDrive file reference.')
        return tuple(external_id.split('|', 1))

    def iter_content(self, external_id: str, chunk_size: int = DEFAULT_CHUNK_SIZE) -> Iterator[bytes]:
        drive_id, item_id = self._split_id(external_id)
        # Graph answers with a 302 to a pre-authenticated download URL; requests drops the
        # Authorization header on the cross-host redirect, which is what Graph expects.
        resp = self._request('GET', f'/drives/{drive_id}/items/{item_id}/content', stream=True, timeout=300)
        if resp.status_code >= 400:
            raise ConnectorError(f'Could not download file from OneDrive ({resp.status_code}).')
        try:
            for chunk in resp.iter_content(chunk_size=chunk_size):
                if chunk:
                    yield chunk
        finally:
            resp.close()

    def _ensure_folder(self, drive_id: str, parent_id: str, subfolder: str) -> str:
        for segment in [s for s in subfolder.replace('\\', '/').split('/') if s]:
            resp = self._request('GET', f'/drives/{drive_id}/items/{parent_id}:/{quote(segment)}')
            if resp.status_code == 200:
                parent_id = resp.json()['id']
                continue
            created = self._request('POST', f'/drives/{drive_id}/items/{parent_id}/children', json={
                'name': segment, 'folder': {}, '@microsoft.graph.conflictBehavior': 'fail',
            })
            if created.status_code >= 400:
                raise ConnectorError(f'Could not create OneDrive folder "{segment}": {created.text[:200]}')
            parent_id = created.json()['id']
        return parent_id

    def upload(self, file_name: str, fileobj: BinaryIO, size: int, subfolder: str = '') -> RemoteFile:
        drive_id, root_id = self._resolve_root()
        parent_id = self._ensure_folder(drive_id, root_id, subfolder) if subfolder else root_id
        name_q = quote(file_name)

        if size <= SIMPLE_UPLOAD_LIMIT:
            resp = self._request(
                'PUT', f'/drives/{drive_id}/items/{parent_id}:/{name_q}:/content',
                params={'@microsoft.graph.conflictBehavior': 'rename'}, data=fileobj.read(),
            )
        else:
            session = self._request('POST', f'/drives/{drive_id}/items/{parent_id}:/{name_q}:/createUploadSession',
                                    json={'item': {'@microsoft.graph.conflictBehavior': 'rename'}})
            if session.status_code >= 400:
                raise ConnectorError(f'Could not start OneDrive upload: {session.text[:200]}')
            upload_url = session.json()['uploadUrl']
            offset = 0
            resp = None
            while offset < size:
                chunk = fileobj.read(UPLOAD_CHUNK)
                if not chunk:
                    break
                end = offset + len(chunk) - 1
                # The upload URL is pre-authenticated: it must NOT receive the bearer token.
                resp = self.session.put(upload_url, data=chunk, timeout=300, headers={
                    'Content-Length': str(len(chunk)),
                    'Content-Range': f'bytes {offset}-{end}/{size}',
                })
                if resp.status_code >= 400:
                    raise ConnectorError(f'OneDrive upload failed: {resp.text[:200]}')
                offset = end + 1
        if resp is None or resp.status_code >= 400:
            raise ConnectorError(f'OneDrive upload failed: {getattr(resp, "text", "")[:200]}')
        item = resp.json()
        rel = f"{subfolder.strip('/')}/{item['name']}" if subfolder else item['name']
        return RemoteFile(
            external_id=f"{drive_id}|{item['id']}",
            name=item['name'],
            relative_path=rel,
            size=int(item.get('size') or size),
            modified=_parse_dt(item.get('lastModifiedDateTime')),
            mime_type=(item.get('file') or {}).get('mimeType', ''),
            web_url=item.get('webUrl', ''),
        )
