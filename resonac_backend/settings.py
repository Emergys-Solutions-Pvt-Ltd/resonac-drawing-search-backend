import os
from pathlib import Path
from datetime import timedelta

# Build paths inside the project like this: BASE_DIR / 'subdir'.
BASE_DIR = Path(__file__).resolve().parent.parent

SECRET_KEY = 'django-insecure-resonac-drawing-search-backend-secret-key-prod-ready'

DEBUG = True

ALLOWED_HOSTS = ['*']

# Application definition

INSTALLED_APPS = [
    'django.contrib.admin',
    'django.contrib.auth',
    'django.contrib.contenttypes',
    'django.contrib.sessions',
    'django.contrib.messages',
    'django.contrib.staticfiles',

    # Third party apps
    'rest_framework',
    'rest_framework_simplejwt',
    'corsheaders',

    # Local apps
    'api.apps.ApiConfig',
]

MIDDLEWARE = [
    'corsheaders.middleware.CorsMiddleware',
    'django.middleware.security.SecurityMiddleware',
    'django.contrib.sessions.middleware.SessionMiddleware',
    'django.middleware.common.CommonMiddleware',
    'django.middleware.csrf.CsrfViewMiddleware',
    'django.contrib.auth.middleware.AuthenticationMiddleware',
    'django.contrib.messages.middleware.MessageMiddleware',
    'django.middleware.clickjacking.XFrameOptionsMiddleware',
]

ROOT_URLCONF = 'resonac_backend.urls'

TEMPLATES = [
    {
        'BACKEND': 'django.template.backends.django.DjangoTemplates',
        'DIRS': [],
        'APP_DIRS': True,
        'OPTIONS': {
            'context_processors': [
                'django.template.context_processors.debug',
                'django.template.context_processors.request',
                'django.contrib.auth.context_processors.auth',
                'django.contrib.messages.context_processors.messages',
            ],
        },
    },
]

WSGI_APPLICATION = 'resonac_backend.wsgi.application'

def _load_env_file(path):
    """Minimal .env loader (KEY=VALUE lines); real environment variables take precedence."""
    if not path.is_file():
        return
    for line in path.read_text(encoding='utf-8').splitlines():
        line = line.strip()
        if not line or line.startswith('#') or '=' not in line:
            continue
        key, value = line.split('=', 1)
        os.environ.setdefault(key.strip(), value.strip().strip('"').strip("'"))


_load_env_file(BASE_DIR / '.env')


def env_list(name, default=''):
    return [v.strip().lower().lstrip('.') for v in os.environ.get(name, default).split(',') if v.strip()]


# Database: SQLite for local development, Resonac-provided SQL Server in deployment (DB_ENGINE=mssql).
if os.environ.get('DB_ENGINE', 'sqlite').lower() == 'mssql':
    DATABASES = {
        'default': {
            'ENGINE': 'mssql',  # pip install mssql-django
            'NAME': os.environ.get('DB_NAME', 'ResonacDrawingSearch'),
            'USER': os.environ.get('DB_USER', ''),
            'PASSWORD': os.environ.get('DB_PASSWORD', ''),
            'HOST': os.environ.get('DB_HOST', 'localhost'),
            'PORT': os.environ.get('DB_PORT', '1433'),
            'OPTIONS': {
                'driver': os.environ.get('DB_DRIVER', 'ODBC Driver 18 for SQL Server'),
                'extra_params': os.environ.get('DB_EXTRA_PARAMS', 'TrustServerCertificate=yes'),
            },
        }
    }
else:
    DATABASES = {
        'default': {
            'ENGINE': 'django.db.backends.sqlite3',
            'NAME': os.environ.get('SQLITE_PATH') or BASE_DIR / 'db.sqlite3',
        }
    }

AUTH_USER_MODEL = 'api.CustomUser'

AUTH_PASSWORD_VALIDATORS = [
    {
        'NAME': 'django.contrib.auth.password_validation.UserAttributeSimilarityValidator',
    },
    {
        'NAME': 'django.contrib.auth.password_validation.MinimumLengthValidator',
    },
    {
        'NAME': 'django.contrib.auth.password_validation.CommonPasswordValidator',
    },
    {
        'NAME': 'django.contrib.auth.password_validation.NumericPasswordValidator',
    },
]

LANGUAGE_CODE = 'en-us'

TIME_ZONE = 'UTC'

USE_I18N = True

USE_TZ = True

STATIC_URL = 'static/'
STATIC_ROOT = BASE_DIR / 'staticfiles'

MEDIA_URL = '/media/'
MEDIA_ROOT = BASE_DIR / 'media'

DEFAULT_AUTO_FIELD = 'django.db.models.BigAutoField'

# Django REST Framework Settings
REST_FRAMEWORK = {
    'DEFAULT_AUTHENTICATION_CLASSES': (
        'rest_framework_simplejwt.authentication.JWTAuthentication',
        'rest_framework.authentication.SessionAuthentication',
        'rest_framework.authentication.BasicAuthentication',
    ),
    'DEFAULT_PERMISSION_CLASSES': (
        'rest_framework.permissions.AllowAny',
    ),
}

# Simple JWT Settings
SIMPLE_JWT = {
    'ACCESS_TOKEN_LIFETIME': timedelta(days=1),
    'REFRESH_TOKEN_LIFETIME': timedelta(days=7),
    'ROTATE_REFRESH_TOKENS': True,
    'AUTH_HEADER_TYPES': ('Bearer',),
}

# CORS Settings
CORS_ALLOW_ALL_ORIGINS = True
CORS_ALLOW_CREDENTIALS = True

# ---------------------------------------------------------------------------
# Drawing repository (File Repository Connector)
# ---------------------------------------------------------------------------
# File types indexed from repository folders (scope: .dwg, .pdf, .tif/.tiff, .txt)
REPOSITORY_ALLOWED_EXTENSIONS = env_list('REPOSITORY_ALLOWED_EXTENSIONS', 'dwg,dxf,dwf,pdf,tif,tiff,txt')
# File types accepted during document addition (defaults to the list above)
ALLOWED_UPLOAD_EXTENSIONS = env_list('ALLOWED_UPLOAD_EXTENSIONS') or REPOSITORY_ALLOWED_EXTENSIONS
MAX_UPLOAD_SIZE_MB = int(os.environ.get('MAX_UPLOAD_SIZE_MB', '500'))
# Mandatory metadata when a document is added (to be confirmed with Resonac)
DOCUMENT_REQUIRED_FIELDS = env_list('DOCUMENT_REQUIRED_FIELDS', 'document,title')

# OneDrive / SharePoint (Microsoft Graph, app-only). Secrets only via environment variables.
ONEDRIVE_TENANT_ID = os.environ.get('ONEDRIVE_TENANT_ID', '')
ONEDRIVE_CLIENT_ID = os.environ.get('ONEDRIVE_CLIENT_ID', '')
ONEDRIVE_CLIENT_SECRET = os.environ.get('ONEDRIVE_CLIENT_SECRET', '')
ONEDRIVE_ACCESS_TOKEN = os.environ.get('ONEDRIVE_ACCESS_TOKEN', '')  # optional, for testing

# Google Drive (service account recommended; API key works for "anyone with link" folders, read-only)
GOOGLE_SERVICE_ACCOUNT_FILE = os.environ.get('GOOGLE_SERVICE_ACCOUNT_FILE', '')
GOOGLE_SERVICE_ACCOUNT_JSON = os.environ.get('GOOGLE_SERVICE_ACCOUNT_JSON', '')
GOOGLE_API_KEY = os.environ.get('GOOGLE_API_KEY', '')

# Regexes that extract SAP key fields from file names; None = built-in defaults
# (see api/services/filename_parser.py). Named groups: number, type, part, version.
DRAWING_FILENAME_PATTERNS = None
# Extra SAP extract column aliases, e.g. {'plant': ['Werk']}
SAP_COLUMN_ALIASES = {}

LOGGING = {
    'version': 1,
    'disable_existing_loggers': False,
    'handlers': {'console': {'class': 'logging.StreamHandler'}},
    'loggers': {'api': {'handlers': ['console'], 'level': os.environ.get('API_LOG_LEVEL', 'INFO')}},
}
