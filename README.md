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

## Verification & Testing

Run backend test suite:
```bash
python manage.py test api
```
