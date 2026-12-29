"""
Django settings for hnn_oncology project.
Head & Neck Oncology Clinical Database & MDT System.
Kidwai Memorial Institute of Oncology (KMIO).
Default local port: 8003
"""

from pathlib import Path
import importlib.util
import os
import sys
import hashlib

# OpenSSL hashlib compatibility shim for ReportLab 4.x
_orig_md5 = hashlib.md5
def _safe_md5(*args, **kwargs):
    kwargs.pop('usedforsecurity', None)
    return _orig_md5(*args, **kwargs)
hashlib.md5 = _safe_md5

try:
    import reportlab.pdfbase.pdfdoc as _pdfdoc
    _pdfdoc.md5 = _safe_md5
except Exception:
    pass

BASE_DIR = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(BASE_DIR / 'apps'))

try:
    from dotenv import load_dotenv
    load_dotenv(BASE_DIR / '.env')
except ImportError:
    pass

SECRET_KEY = os.getenv('DJANGO_SECRET_KEY', 'django-insecure-hnn-mdt-oncology-database-key-2026-kmio')
DEBUG = os.getenv('DJANGO_DEBUG', 'True').lower() in ('1', 'true', 'yes')
ALLOWED_HOSTS = [
    h.strip()
    for h in os.getenv('DJANGO_ALLOWED_HOSTS', '*').split(',')
    if h.strip()
] or ['*']

LAN_HTTPS_PORT = os.getenv('LAN_HTTPS_PORT', '8003').strip() or '8003'
USE_HTTPS = os.getenv('DJANGO_HTTPS', os.getenv('USE_HTTPS', 'False')).lower() in ('1', 'true', 'yes')

_trusted_origins = os.getenv('DJANGO_CSRF_TRUSTED_ORIGINS', '').strip()
if _trusted_origins:
    CSRF_TRUSTED_ORIGINS = [o.strip() for o in _trusted_origins.split(',') if o.strip()]
elif USE_HTTPS:
    CSRF_TRUSTED_ORIGINS = [
        f'https://192.168.5.99:{LAN_HTTPS_PORT}',
        f'https://localhost:{LAN_HTTPS_PORT}',
        f'https://127.0.0.1:{LAN_HTTPS_PORT}',
    ]

INSTALLED_APPS = [
    'django.contrib.admin',
    'django.contrib.auth',
    'django.contrib.contenttypes',
    'django.contrib.sessions',
    'django.contrib.messages',
    'django.contrib.staticfiles',

    # Domain Applications
    'core.apps.CoreConfig',
    'patients.apps.PatientsConfig',
    'clinical.apps.ClinicalConfig',
    'investigations.apps.InvestigationsConfig',
    'treatment_planning.apps.TreatmentPlanningConfig',
    'mdt.apps.MdtConfig',
    'radiotherapy.apps.RadiotherapyConfig',
    'systemic.apps.SystemicConfig',
    'followup.apps.FollowupConfig',
    'documents.apps.DocumentsConfig',
]

MIDDLEWARE = [
    'django.middleware.security.SecurityMiddleware',
    *(
        ['whitenoise.middleware.WhiteNoiseMiddleware']
        if importlib.util.find_spec('whitenoise') is not None
        else []
    ),
    'django.contrib.sessions.middleware.SessionMiddleware',
    'django.middleware.common.CommonMiddleware',
    'django.middleware.csrf.CsrfViewMiddleware',
    'django.contrib.auth.middleware.AuthenticationMiddleware',
    'django.contrib.messages.middleware.MessageMiddleware',
    'django.middleware.clickjacking.XFrameOptionsMiddleware',
    'core.recent_patients.RecentPatientMiddleware',
]

ROOT_URLCONF = 'hnn_oncology.urls'

TEMPLATES = [
    {
        'BACKEND': 'django.template.backends.django.DjangoTemplates',
        'DIRS': [BASE_DIR / 'templates'],
        'APP_DIRS': True,
        'OPTIONS': {
            'context_processors': [
                'django.template.context_processors.debug',
                'django.template.context_processors.request',
                'django.contrib.auth.context_processors.auth',
                'django.contrib.messages.context_processors.messages',
                'core.context_processors.app_branding',
            ],
        },
    },
]

WSGI_APPLICATION = 'hnn_oncology.wsgi.application'

DB_ENGINE = os.getenv('DB_ENGINE', '').lower()
if DB_ENGINE in ('postgres', 'postgresql'):
    DATABASES = {
        'default': {
            'ENGINE': 'django.db.backends.postgresql',
            'NAME': os.getenv('DB_NAME', os.getenv('POSTGRES_DB', 'hnn_oncology')),
            'USER': os.getenv('DB_USER', os.getenv('POSTGRES_USER', 'postgres')),
            'PASSWORD': os.getenv('DB_PASSWORD', os.getenv('POSTGRES_PASSWORD', '')),
            'HOST': os.getenv('DB_HOST', '127.0.0.1'),
            'PORT': os.getenv('DB_PORT', '5432'),
        }
    }
else:
    DATABASES = {
        'default': {
            'ENGINE': 'django.db.backends.sqlite3',
            'NAME': BASE_DIR / 'db.sqlite3',
        }
    }

AUTH_PASSWORD_VALIDATORS = [
    {'NAME': 'django.contrib.auth.password_validation.UserAttributeSimilarityValidator'},
    {'NAME': 'django.contrib.auth.password_validation.MinimumLengthValidator', 'OPTIONS': {'min_length': 6}},
]

LANGUAGE_CODE = 'en-us'
TIME_ZONE = 'Asia/Kolkata'
USE_I18N = True
USE_TZ = True

STATIC_URL = '/static/'
STATICFILES_DIRS = [BASE_DIR / 'static']
STATIC_ROOT = BASE_DIR / 'staticfiles'

MEDIA_URL = '/media/'
MEDIA_ROOT = BASE_DIR / 'media'

BACKUP_DIR = BASE_DIR / 'backups'

DEFAULT_AUTO_FIELD = 'django.db.models.BigAutoField'

LOGIN_URL = '/login/'
LOGIN_REDIRECT_URL = '/'
LOGOUT_REDIRECT_URL = '/login/'

FILE_UPLOAD_MAX_MEMORY_SIZE = 25 * 1024 * 1024  # 25 MB
DATA_UPLOAD_MAX_MEMORY_SIZE = 25 * 1024 * 1024
