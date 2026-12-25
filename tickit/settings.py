"""
Django settings for tickit project — HelpDesk Pro v2
Compatible with Django 5.2 LTS + Python 3.13
"""
from datetime import date
from email.utils import formataddr
from pathlib import Path

import environ
from django.core.exceptions import ImproperlyConfigured

BASE_DIR = Path(__file__).resolve().parent.parent

# ── Environment ────────────────────────────────────────────────────
env = environ.Env(
    # Off unless .env turns it on: a debug page shows code, settings and SQL.
    DEBUG=(bool, False),
    SLA_P1_HOURS=(int, 6),
    SLA_P2_HOURS=(int, 12),
    SLA_P3_HOURS=(int, 24),
    SLA_P4_HOURS=(int, 48),
)
environ.Env.read_env(BASE_DIR / '.env')

SECRET_KEY = env('SECRET_KEY')
POWERBI_API_KEY = env('POWERBI_API_KEY', default='')
DEBUG = env('DEBUG')
# The example keys are public, so a live site refuses to start with them.
for name, value, example in (('SECRET_KEY', SECRET_KEY, 'your-django-secret-key'),
                             ('POWERBI_API_KEY', POWERBI_API_KEY, 'generate-a-long-random-string')):
    if value == example and not DEBUG:
        raise ImproperlyConfigured(
            f'{name} in .env is still the example value. Make your own with: '
            'python -c "import secrets; print(secrets.token_urlsafe(50))"')
ALLOWED_HOSTS = env.list('ALLOWED_HOSTS', default=['localhost', '127.0.0.1'])

# Default resolution hours per priority, used when no SLA policy matches a
# ticket. Change in .env without touching code; SLA policies (Admin > SLA)
# override these and add response targets.
SLA_HOURS = {
    'P1': env('SLA_P1_HOURS'),
    'P2': env('SLA_P2_HOURS'),
    'P3': env('SLA_P3_HOURS'),
    'P4': env('SLA_P4_HOURS'),
}

# Working hours, on the company's own clock (TIME_ZONE below). Turnaround time
# and SLA deadlines count only the time inside them.
WORK_START_HOUR = env.int('WORK_START_HOUR', default=9)
WORK_END_HOUR   = env.int('WORK_END_HOUR', default=18)
WORK_DAYS       = tuple(int(d) for d in env.list('WORK_DAYS', default=['0', '1', '2', '3', '4']))  # 0 = Monday
WORK_HOLIDAYS   = tuple(date.fromisoformat(d) for d in env.list('WORK_HOLIDAYS', default=[]))
if not WORK_DAYS or not 0 <= WORK_START_HOUR < WORK_END_HOUR <= 24 or not set(WORK_DAYS) <= set(range(7)):
    raise ImproperlyConfigured(
        'Check the working hours in .env: WORK_START_HOUR must come before WORK_END_HOUR (0 to 24), '
        'and WORK_DAYS needs at least one day from 0 (Monday) to 6 (Sunday).')
# False makes SLA deadlines run day and night instead.
SLA_WORKING_HOURS_ONLY = env.bool('SLA_WORKING_HOURS_ONLY', default=True)

# Support mailbox: emails sent here become tickets (python manage.py background)
SUPPORT_IMAP_HOST     = env('SUPPORT_IMAP_HOST', default='imap.gmail.com')
SUPPORT_IMAP_USER     = env('SUPPORT_IMAP_USER', default='')
SUPPORT_IMAP_PASSWORD = env('SUPPORT_IMAP_PASSWORD', default='')
# Only senders from these domains raise tickets directly (comma-separated,
# e.g. "company.com"). Empty means any known user. Everyone else is held
# for an Admin to review.
SUPPORT_ALLOWED_DOMAINS = [d.strip().lower() for d in env('SUPPORT_ALLOWED_DOMAINS', default='').split(',') if d.strip()]
# The From address of an email can be forged. Mail only acts as a user when
# the mail provider's Authentication-Results header (added by SUPPORT_AUTHSERV_ID,
# mx.google.com for Gmail) shows a DKIM or DMARC pass for the sender's domain.
# Anything else waits for an Admin. Turn off only for local testing.
SUPPORT_REQUIRE_SENDER_AUTH = env.bool('SUPPORT_REQUIRE_SENDER_AUTH', default=True)
SUPPORT_AUTHSERV_ID         = env('SUPPORT_AUTHSERV_ID', default='mx.google.com')

# Twilio (WhatsApp messages) is switched off. See the note in Ticket.save(), vats/models.py.
# TWILIO_ACCOUNT_SID = env('TWILIO_ACCOUNT_SID', default='')
# TWILIO_AUTH_TOKEN  = env('TWILIO_AUTH_TOKEN',  default='')
# TWILIO_FROM_NUMBER = env('TWILIO_FROM_NUMBER', default='')
# TWILIO_TO_NUMBER   = env('TWILIO_TO_NUMBER',   default='')

# Phone numbers are saved without a country code. This one goes in front of them
# in the WhatsApp button on a ticket: 1 is Canada and the United States.
PHONE_COUNTRY_CODE = env('PHONE_COUNTRY_CODE', default='1')

# ── Apps ───────────────────────────────────────────────────────────
INSTALLED_APPS = [
    'django.contrib.admin',
    'django.contrib.auth',
    'django.contrib.contenttypes',
    'django.contrib.sessions',
    'django.contrib.messages',
    'django.contrib.staticfiles',

    # Your apps
    'registration',
    'vats',

    # REST API (new in v2)
    'rest_framework',
    'django_filters',
]

MIDDLEWARE = [
    'django.middleware.security.SecurityMiddleware',
    'tickit.middleware.security_headers',
    'tickit.middleware.request_size',
    'django.contrib.sessions.middleware.SessionMiddleware',
    'django.middleware.common.CommonMiddleware',
    'django.middleware.csrf.CsrfViewMiddleware',
    'django.contrib.auth.middleware.AuthenticationMiddleware',
    'django.contrib.messages.middleware.MessageMiddleware',
    'django.middleware.clickjacking.XFrameOptionsMiddleware',
    'vats.company.company_time',
]

ROOT_URLCONF = 'tickit.urls'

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
                # Feeds the topbar notification bell on every page
                'vats.context_processors.notifications',
            ],
        },
    },
]

WSGI_APPLICATION = 'tickit.wsgi.application'

# ── Database (SQLite — same as original) ───────────────────────────
DATABASES = {
    'default': {
        'ENGINE': 'django.db.backends.sqlite3',
        'NAME': BASE_DIR / 'db.sqlite3',
        # The site and `manage.py background` write to this file at the same time.
        # Each waits for its turn, up to 20 seconds, before it starts. Otherwise the
        # second one stops halfway with "database is locked".
        'OPTIONS': {'transaction_mode': 'IMMEDIATE', 'timeout': 20},
    }
}

# ── Auth ───────────────────────────────────────────────────────────
AUTH_USER_MODEL     = 'registration.User'
LOGIN_URL           = 'login'
LOGIN_REDIRECT_URL  = 'home'
LOGOUT_URL          = 'logout'
LOGOUT_REDIRECT_URL = 'login'

AUTH_PASSWORD_VALIDATORS = [
    {'NAME': 'django.contrib.auth.password_validation.UserAttributeSimilarityValidator'},
    {'NAME': 'django.contrib.auth.password_validation.MinimumLengthValidator'},
    {'NAME': 'django.contrib.auth.password_validation.CommonPasswordValidator'},
    {'NAME': 'django.contrib.auth.password_validation.NumericPasswordValidator'},
]

# ── Django REST Framework ──────────────────────────────────────────
REST_FRAMEWORK = {
    'DEFAULT_AUTHENTICATION_CLASSES': [
        'rest_framework.authentication.SessionAuthentication',
    ],
    'DEFAULT_PERMISSION_CLASSES': [
        'rest_framework.permissions.IsAuthenticated',
    ],
    'DEFAULT_FILTER_BACKENDS': [
        'django_filters.rest_framework.DjangoFilterBackend',
        'rest_framework.filters.SearchFilter',
        'rest_framework.filters.OrderingFilter',
    ],
    'DEFAULT_PAGINATION_CLASS': 'rest_framework.pagination.PageNumberPagination',
    'PAGE_SIZE': 25,
    # Django REST Framework's clickable pages are for development only.
    'DEFAULT_RENDERER_CLASSES': ['rest_framework.renderers.JSONRenderer']
                                + (['rest_framework.renderers.BrowsableAPIRenderer'] if DEBUG else []),
}

# ── Email ──────────────────────────────────────────────────────────
# Gmail unless .env names another mail server.
EMAIL_BACKEND       = 'tickit.email_backend.EmailBackend'
EMAIL_HOST          = env('EMAIL_HOST', default='smtp.gmail.com')
EMAIL_PORT          = env.int('EMAIL_PORT', default=587)
EMAIL_USE_TLS       = True
EMAIL_TIMEOUT       = 20    # seconds before giving up on a mail server that does not answer
EMAIL_HOST_USER     = env('EMAIL_HOST_USER',     default='')
EMAIL_HOST_PASSWORD = env('EMAIL_HOST_PASSWORD', default='')
# The name people see in their inbox and at the top of each email.
EMAIL_FROM_NAME     = env('EMAIL_FROM_NAME', default='HelpDesk Pro')
# Only needed when the mail server's user name is not an email address.
EMAIL_FROM_ADDRESS  = env('EMAIL_FROM_ADDRESS', default=EMAIL_HOST_USER)
# For a demo: every email goes to this one address, and its subject says who it was for.
EMAIL_ALL_TO        = env('EMAIL_ALL_TO', default='')
DEFAULT_FROM_EMAIL  = formataddr((EMAIL_FROM_NAME, EMAIL_FROM_ADDRESS or 'webmaster@localhost'))
# Where people open the site, e.g. https://help.company.com. Emails link to it;
# without it they carry no link.
SITE_URL            = env('SITE_URL', default='http://localhost:8000' if DEBUG else '').rstrip('/')

# ── Static files ───────────────────────────────────────────────────
STATIC_URL  = '/static/'
STATICFILES_DIRS = [BASE_DIR / 'static']   # your static/ folder with css/main.css
STATIC_ROOT = BASE_DIR / 'staticfiles'     # for collectstatic in production

# ── Files added to tickets ─────────────────────────────────────────
# Where they are kept: back it up together with the database. Nothing serves
# this folder; vats/views.py hands a file only to someone who may see it.
MEDIA_ROOT        = env('MEDIA_ROOT', default=str(BASE_DIR / 'media'))
ATTACHMENT_MAX_MB = env.int('ATTACHMENT_MAX_MB', default=10)

# ── Signing in ─────────────────────────────────────────────────────
# Failed sign-ins and password-reset requests allowed in LOGIN_LOCKOUT_MINUTES
# before further tries are refused. The limit per network address is far higher,
# because everyone in one office usually shares the same one.
LOGIN_MAX_ATTEMPTS        = env.int('LOGIN_MAX_ATTEMPTS', default=5)
LOGIN_MAX_ATTEMPTS_PER_IP = env.int('LOGIN_MAX_ATTEMPTS_PER_IP', default=50)
LOGIN_LOCKOUT_MINUTES     = env.int('LOGIN_LOCKOUT_MINUTES', default=15)
# The attempts are counted in this cache. Several server processes need a
# shared one, such as dbcache://helpdesk_cache.
CACHES = {'default': env.cache('CACHE_URL', default='locmemcache://?max_entries=10000')}
# A working day, then people sign in again.
SESSION_COOKIE_AGE = env.int('SESSION_HOURS', default=12) * 3600

# ── HTTPS hardening ────────────────────────────────────────────────
# Set USE_HTTPS=True in .env wherever the site is served over HTTPS: cookies
# then travel only over HTTPS, and HTTP requests are redirected to it.
USE_HTTPS = env.bool('USE_HTTPS', default=False)
SESSION_COOKIE_HTTPONLY = True
SECURE_CONTENT_TYPE_NOSNIFF = True
SECURE_REFERRER_POLICY = 'same-origin'
X_FRAME_OPTIONS = 'DENY'
# Added to every page by tickit/middleware.py. Scripts run only from this site's
# own files, so a script smuggled into a ticket would do nothing.
SECURITY_HEADERS = {
    'Content-Security-Policy': (
        "default-src 'self'; script-src 'self'; style-src 'self' 'unsafe-inline'; img-src 'self' data: blob:; "
        "object-src 'none'; base-uri 'self'; form-action 'self'; frame-ancestors 'none'"),
    'Permissions-Policy': 'camera=(), microphone=(), geolocation=(), payment=(), usb=()',
}
# True only when a proxy in front of the app passes on the visitor's address and
# whether they used HTTPS, and strips any copy the visitor sent (Heroku, Render,
# nginx with the matching config).
BEHIND_HTTPS_PROXY = env.bool('BEHIND_HTTPS_PROXY', default=False)
if USE_HTTPS:
    SESSION_COOKIE_SECURE = True
    CSRF_COOKIE_SECURE = True
    SECURE_SSL_REDIRECT = True
    SECURE_HSTS_SECONDS = env.int('SECURE_HSTS_SECONDS', default=3600)
    if BEHIND_HTTPS_PROXY:
        SECURE_PROXY_SSL_HEADER = ('HTTP_X_FORWARDED_PROTO', 'https')

# ── Log ────────────────────────────────────────────────────────────
# What goes wrong is written to the console with its time, on a live site too.
# On its own, Django only does that while DEBUG is on.
LOGGING = {
    'version': 1,
    'disable_existing_loggers': False,
    'formatters': {'dated': {'format': '{asctime} {levelname} {message}', 'datefmt': '%Y-%m-%d %H:%M:%S', 'style': '{'}},
    'handlers': {'console': {'class': 'logging.StreamHandler', 'formatter': 'dated'}},
    'root': {'handlers': ['console'], 'level': 'WARNING'},
    'loggers': {
        'django': {'level': 'INFO'},
        'django.request': {'level': 'ERROR'},       # a page that does not exist is not a fault
    },
}

# ── Misc ───────────────────────────────────────────────────────────
DEFAULT_AUTO_FIELD = 'django.db.models.BigAutoField'
LANGUAGE_CODE = 'en-us'
# The company's own time zone, e.g. America/Vancouver: every time shown, exported
# or emailed is in it, and so are the working hours. Times are stored in UTC.
TIME_ZONE = env('TIME_ZONE', default='America/Toronto')
USE_I18N = True
USE_TZ = True
# NOTE: USE_L10N removed — it no longer exists in Django 4.0+, always True
