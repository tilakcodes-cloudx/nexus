"""
Django settings for nexus_core project.
"""
import os
from pathlib import Path
from dotenv import load_dotenv

load_dotenv()

# Build paths inside the project like this: BASE_DIR / 'subdir'.
BASE_DIR = Path(__file__).resolve().parent.parent

# SECURITY WARNING: keep the secret key used in production secret!
# Read from backend/.env (gitignored). Note this is DJANGO_SECRET_KEY, not
# SECRET_KEY — .env carries an unrelated older SECRET_KEY with a different
# value, and picking that one up would silently invalidate every session/JWT.
# The value here is unchanged from the one previously hardcoded; rotation is
# deferred to the Secrets phase because it signs out all tenant users.
SECRET_KEY = os.getenv('DJANGO_SECRET_KEY')
if not SECRET_KEY:
    raise RuntimeError(
        "DJANGO_SECRET_KEY is not set. Add it to backend/.env — refusing to "
        "start rather than fall back to an insecure default."
    )

# SECURITY WARNING: don't run with debug turned on in production!
#
# Read from backend/.env, and FAIL CLOSED: anything other than an explicit
# affirmative is False. A missing or misspelled DEBUG line yields False, which
# is the safe direction — the previous failure mode was the opposite.
#
# This was HARDCODED `DEBUG = True` until 2026-08-07, on a node serving a real
# tenant. Two consequences, and the second is the one that bit:
#   1. Django rendered full debug pages — stack traces, settings, SQL — to
#      anyone who could trigger an exception. See the ALLOWED_HOSTS gotcha in
#      CLAUDE.md, where `Host: 192.168.31.131` returning a debug page was being
#      used as a DIAGNOSTIC. That discriminator changes shape now: with
#      DEBUG False it is a plain 404, not a debug page.
#   2. Because it was a literal, it did not read this .env value at all — so
#      `DEBUG=True` in .env was inert, and any guard written as
#      `if not settings.DEBUG` could never fire on this node. That is how
#      seed_dev_data's first guard was nearly useless; see
#      guard_not_production() in tenants/management/commands/seed_dev_data.py.
#
# Static files are unaffected by this flip: this process runs under uvicorn
# (nexus_core.asgi:application), not `runserver`, so django.contrib.staticfiles
# never served them in the first place — /static/admin/css/base.css was already
# 404 with DEBUG True. Django admin renders unstyled either way. If admin
# styling is ever wanted, that needs STATIC_ROOT + collectstatic + a real
# static handler, which is a separate change.
DEBUG = os.getenv('DEBUG', 'False').strip().lower() in ('1', 'true', 'yes', 'on')

# Host-header validation is ENFORCED — no '*'. The leading-dot entries are
# Django subdomain wildcards: '.orcanexus.online' matches the bare domain AND
# every subdomain, so instant tenant provisioning keeps working with no edit
# here when a new tenant appears. Do NOT replace these with a fixed list of
# today's tenant names, and do NOT re-add '*'.
# nexus-ops/fix-ip.sh only ever APPENDS a detected IP to this list (it used to
# rewrite the whole line back to a '*' literal — fixed 2026-08-02).
ALLOWED_HOSTS = [
    '.orcanexus.online',   # bare domain + every tenant subdomain, current and future
    '.nexus.local',        # bare domain + tenant subdomains, LAN/dev
    '192.168.31.131',      # this host, wlp2s0 (primary route address)
    '192.168.31.100',      # this host, second address on wlp2s0
    '.ssmrvnexus.in',      # SSMRV pilot: bare domain + every tenant subdomain
    'localhost',
    '127.0.0.1',
]

CSRF_TRUSTED_ORIGINS = ['https://api.ssmrvnexus.in']

# Deployment-specific hosts come from the environment, so the same image serves
# any base domain. Unset = no change (the SSMRV values above/below still apply).
import os as _os, re as _re
def _env_host(name):
    v = _os.environ.get(name, '').strip().strip('.').lower()
    return v if _re.fullmatch(r'[a-z0-9]([a-z0-9.-]*[a-z0-9])?', v or '-') and v else ''
_BASE, _API, _DASH = _env_host('NEXUS_BASE_DOMAIN'), _env_host('NEXUS_API_HOST'), _env_host('NEXUS_DASHBOARD_HOST')
# NEXUS_STRICT_HOSTS=on (set by the installer): trust ONLY this install's own domain. The SSMRV / dev hosts
# listed above are dropped. Unset or off = the pilot's behaviour, unchanged.
_STRICT = _os.environ.get('NEXUS_STRICT_HOSTS', '').strip().lower() in ('1', 'true', 'yes', 'on')
if _STRICT:
    ALLOWED_HOSTS = ['localhost', '127.0.0.1']
    CSRF_TRUSTED_ORIGINS = []
if _BASE:
    ALLOWED_HOSTS.append('.' + _BASE)
if _API:
    CSRF_TRUSTED_ORIGINS.append('https://' + _API)

# Application definition
SHARED_APPS = [
    'daphne',
    'django_tenants',
    'tenants',
    'infra',
    'security',
    'containers',
    'django.contrib.contenttypes',
    'django.contrib.auth',
    'django.contrib.admin',
    'django.contrib.sessions',
    'django.contrib.messages',
    'django.contrib.staticfiles',
    'rest_framework',
    'corsheaders',
    'accounts',
]

TENANT_APPS = [
    'django.contrib.contenttypes',
    'django.contrib.auth',
    'django.contrib.admin',
    'django.contrib.sessions',
    'django.contrib.messages',
    'security',
]

INSTALLED_APPS = list(SHARED_APPS) + [app for app in TENANT_APPS if app not in SHARED_APPS]

TENANT_MODEL = "tenants.Tenant"
TENANT_DOMAIN_MODEL = "tenants.Domain"

AUTH_USER_MODEL = "accounts.TenantUser"

MIDDLEWARE = [
    'django_tenants.middleware.main.TenantMainMiddleware',
    'corsheaders.middleware.CorsMiddleware',
    'django.middleware.security.SecurityMiddleware',
    'django.contrib.sessions.middleware.SessionMiddleware',
    'django.middleware.common.CommonMiddleware',
    'django.middleware.csrf.CsrfViewMiddleware',
    'django.contrib.auth.middleware.AuthenticationMiddleware',
    'django.contrib.messages.middleware.MessageMiddleware',
    'django.middleware.clickjacking.XFrameOptionsMiddleware',
]

ROOT_URLCONF = 'nexus_core.urls'

TEMPLATES = [
    {
        'BACKEND': 'django.template.backends.django.DjangoTemplates',
        'DIRS': [],
        'APP_DIRS': True,
        'OPTIONS': {
            'context_processors': [
                'django.template.context_processors.request',
                'django.contrib.auth.context_processors.auth',
                'django.contrib.messages.context_processors.messages',
            ],
        },
    },
]

WSGI_APPLICATION = 'nexus_core.wsgi.application'

# Database
DATABASES = {
    'default': {
        'ENGINE': 'django_tenants.postgresql_backend',
        'NAME': os.getenv('DB_NAME'),
        'USER': os.getenv('DB_USER'),
        'PASSWORD': os.getenv('DB_PASSWORD'),
        'HOST': os.getenv('DB_HOST'),
        'PORT': os.getenv('DB_PORT'),
    }
}

DATABASE_ROUTERS = (
    'django_tenants.routers.TenantSyncRouter',
)
# Password validation
AUTH_PASSWORD_VALIDATORS = [
    {'NAME': 'django.contrib.auth.password_validation.UserAttributeSimilarityValidator'},
    {'NAME': 'django.contrib.auth.password_validation.MinimumLengthValidator'},
    {'NAME': 'django.contrib.auth.password_validation.CommonPasswordValidator'},
    {'NAME': 'django.contrib.auth.password_validation.NumericPasswordValidator'},
]

# Internationalization
LANGUAGE_CODE = 'en-us'
TIME_ZONE = 'UTC'
USE_I18N = True
USE_TZ = True

# Static files (CSS, JavaScript, Images)
STATIC_URL = 'static/'

DEFAULT_AUTO_FIELD = 'django.db.models.BigAutoField'

# CORS - the pilot dashboard is the only browser origin that calls this API.
CORS_ALLOW_ALL_ORIGINS = False
CORS_ALLOWED_ORIGINS = [] if _STRICT else ['https://app.ssmrvnexus.in']
if _DASH:
    CORS_ALLOWED_ORIGINS.append('https://' + _DASH)
ASGI_APPLICATION = "nexus_core.asgi.application"

CHANNEL_LAYERS = {
    "default": {
        "BACKEND": "channels_redis.core.RedisChannelLayer",
        "CONFIG": {
            "hosts": [("localhost", 6379)],
        },
    },
}


# ============================================================
#  Authentication — DRF + SimpleJWT (added for NEXUS auth)
# ============================================================
from datetime import timedelta

REST_FRAMEWORK = {
    'DEFAULT_AUTHENTICATION_CLASSES': (
        'rest_framework_simplejwt.authentication.JWTAuthentication',
    ),
    'DEFAULT_PERMISSION_CLASSES': (
        'rest_framework.permissions.IsAuthenticated',
    ),
}

SIMPLE_JWT = {
    'ACCESS_TOKEN_LIFETIME': timedelta(hours=8),
    'REFRESH_TOKEN_LIFETIME': timedelta(days=7),
    'ROTATE_REFRESH_TOKENS': True,
}
