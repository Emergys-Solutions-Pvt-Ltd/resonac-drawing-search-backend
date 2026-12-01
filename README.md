# Resonac Drawing Search - Backend API (Django)

This repository contains the Python Django REST API backend project for the **Resonac Drawing Search Platform**.

---

## Technical Features

- **Entities & Django Models**:
  - `CustomUser`: Extended Django user model (`role`: Admin/Engineer/Viewer, `status`: Active/Inactive, `avatar_color`, `last_active`).
  - `PermissionItem`: Granular permissions (`search`, `view`, `download`, `manage_users`, `manage_metadata`).
  - `RolePermission`: Role to permissions mapping with descriptions.
  - `Building`: Building codes and names (e.g., `B-12`, `HQ-1`).
  - `Equipment`: Equipment codes and names (e.g., `EQ-044`, `EQ-201`).
  - `DrawingDocument`: Complete drawing document metadata with status (`Approved`, `Draft`, `Pending`, `Archived`), versions, subtitles, and file upload capabilities.

- **Authentication**:
  - JSON Web Tokens (JWT) using `djangorestframework-simplejwt`.
  - Token Obtain Endpoint: `/api/auth/token/`
  - Token Refresh Endpoint: `/api/auth/token/refresh/`
  - Profile Endpoint: `/api/auth/me/`

- **Django Admin Panel**:
  - Full admin management enabled at `/admin/`.
  - Rich filter options, search capabilities, and customized model displays.

- **REST API Endpoints**:
  - `/api/documents/` - CRUD for drawing documents with search, filtering (building, status, file format), and ordering.
  - `/api/users/` - User access control management.
  - `/api/permissions/` - List system permissions.
  - `/api/roles/` - View and update role-permission associations.
  - `/api/buildings/` & `/api/equipments/` - Metadata management.
  - `/api/mock-data/` - Combined bootstrap endpoint for instant frontend initialization.

---

## Quick Start Guide

### 1. Install Dependencies
```bash
pip install -r requirements.txt
```

### 2. Run Database Migrations
```bash
python manage.py migrate
```

### 3. Seed Initial Data & Create Admin Account
```bash
python manage.py seed_data
```

> **Default Admin Credentials:**
> - **Username**: `admin`
> - **Password**: `admin123`

### 4. Run Development Server
```bash
python manage.py runserver 8000
```
- **REST API URL**: `http://127.0.0.1:8000/api/`
- **Django Admin Panel**: `http://127.0.0.1:8000/admin/`

---

## Drawing Repository Indexing & SAP Metadata (Scope Part 1 & 2)

Drawings stay in their existing folder; the application stores **metadata and a file reference only**
and streams the original file on demand. A repository folder can be:

| Type | `--type` | `--location` example | Credentials (environment / `.env`) |
|---|---|---|---|
| Windows share / mapped drive / local folder | `local` | `\\fileserver\eng\Drawings` or `Z:\Drawings` | Service account running the app needs read access |
| Shared OneDrive / SharePoint folder | `onedrive` | Sharing link from *Copy link*, or a path + `--config '{"drive_id": "..."}'` / `{"user": "upn"}` / `{"site_id": "..."}` | `ONEDRIVE_TENANT_ID`, `ONEDRIVE_CLIENT_ID`, `ONEDRIVE_CLIENT_SECRET` (Entra app, `Files.Read.All`; `Files.ReadWrite.All` for uploads) |
| Shared Google Drive folder / Shared Drive | `gdrive` | `https://drive.google.com/drive/folders/<id>` or the folder ID | `GOOGLE_SERVICE_ACCOUNT_FILE` (share the folder with the service account) or `GOOGLE_API_KEY` for "anyone with the link" folders (read-only) |

Copy `.env.example` to `.env` for the settings. Secrets are never stored in the database.

### Typical flow
```bash
# 1. Register the folder (repeat for several folders; --upload-target marks where new documents go)
python manage.py add_repository_source --name "Engineering Share" --type local --location "\\fileserver\eng\Drawings" --test
python manage.py add_repository_source --name "Shared OneDrive" --type onedrive --location "https://contoso.sharepoint.com/:f:/s/Eng/Ab12..." --test
python manage.py add_repository_source --name "Shared GDrive" --type gdrive --location "https://drive.google.com/drive/folders/1AbC..." --upload-target --upload-subfolder Uploads --test

# 2. Import the SAP ECC extract (Excel or CSV; SAP technical or business column names)
python manage.py import_sap_metadata sap_extract.xlsx

# 3. Scan folders, map files to SAP metadata, publish to search (schedule this for re-indexing)
python manage.py scan_repository

# 4. Excel validation / mapping report for Resonac review
python manage.py export_validation_report --output validation.xlsx
```

**Mapping rules** (`api/services/indexing.py`): exact file name from the SAP extract → Document Number +
Type + Part + Version parsed from the file name → Document Number only. Results: `Matched`, `Partial`,
`Ambiguous`, `Unmatched`; SAP rows without a file are `No File`. File-name patterns can be changed with
`DRAWING_FILENAME_PATTERNS`, and extra SAP column names can be added with `SAP_COLUMN_ALIASES` in settings.

**SQL validation views:** `vw_file_mapping`, `vw_matched_documents`, `vw_files_without_metadata`,
`vw_unmatched_sap_metadata`, `vw_duplicate_files`, `vw_mapping_summary`.

**Database:** SQLite by default; set `DB_ENGINE=mssql` (+ `DB_*` variables, `pip install mssql-django`)
for the Resonac SQL Server.

### New / extended API endpoints
- `GET /api/documents/?revision=&plant=&document_type=&mapping_status=&source=&origin=` — new filters;
  `?page=&page_size=` (opt-in pagination) and `?ordering=title,-revision`.
- `GET /api/documents/{id}/file/` — streams the original from the share / OneDrive / Google Drive
  (`?download=1` for attachment). `fileUrl` in document responses points here; `openUrl` is the
  OneDrive/Drive viewer link or the UNC path.
- `POST /api/documents/` (multipart with `document_file`) — document addition: the file is stored in the
  upload-target source and its metadata (incl. `revision`) is saved. Without an upload target the file
  goes to `MEDIA_ROOT` as before.
- Admin only: `/api/sources/` (CRUD, `POST {id}/test-connection/`, `POST {id}/scan/`, `POST scan-all/`),
  `/api/indexed-files/`, `/api/sap-metadata/` (`POST import/` with an Excel/CSV `file`),
  `GET /api/validation/summary/`, `GET /api/validation/report/` (xlsx), `POST /api/validation/run-mapping/`.

---

## Verification & Testing

Run backend test suite:
```bash
python manage.py test api
```
