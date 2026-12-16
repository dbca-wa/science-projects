# region Imports ===============================================================================
import logging
import os
from logging import LogRecord
from pathlib import Path

import dj_database_url
import environ
import sentry_sdk

# endregion ========================================================================================

# region Project ENV ===================================================================
env = environ.Env()

BASE_DIR = Path(__file__).resolve().parent.parent
env.read_env(
    os.path.join(BASE_DIR, ".env"), overwrite=True
)  # Env takes precedence over shell / pc configured vars

# Environ detection
ENVIRONMENT = env("ENVIRONMENT", default="development")
DEBUG = ENVIRONMENT == "development"
TESTING = os.environ.get("PYTEST_RUNNING", "0") == "1"

# Core settings
SECRET_KEY = env("SECRET_KEY")
DATABASE_URL = env("DATABASE_URL")

# API configurations
EXTERNAL_PASS = env("EXTERNAL_PASS")
LIBRARY_API_URL = env("LIBRARY_API_URL")
LIBRARY_BEARER_TOKEN = env("LIBRARY_BEARER_TOKEN")
IT_ASSETS_ACCESS_TOKEN = env("IT_ASSETS_ACCESS_TOKEN")
IT_ASSETS_USER = env("IT_ASSETS_USER")

# IT Assets URL configuration
IT_ASSETS_URLS = {
    "development": "https://itassets-uat.dbca.wa.gov.au/api/v3/departmentuser/",
    "staging": "https://itassets-uat.dbca.wa.gov.au/api/v3/departmentuser/",
    "production": "https://itassets.dbca.wa.gov.au/api/v3/departmentuser/",
}
IT_ASSETS_URL = IT_ASSETS_URLS.get(ENVIRONMENT)

# Domain configuration
DOMAINS = {
    "development": {
        "main": "127.0.0.1:3000",
        "backend": "127.0.0.1:8000",
        "profiles": "127.0.0.1:8000",
    },
    "staging": {
        "main": "scienceprojects-test.dbca.wa.gov.au",
        "profiles": "science-profiles-test.dbca.wa.gov.au",
    },
    "production": {
        "main": "scienceprojects.dbca.wa.gov.au",
        "profiles": "science-profiles.dbca.wa.gov.au",
    },
}
CURRENT_DOMAINS = DOMAINS.get(ENVIRONMENT)

# Site URL configuration
if DEBUG:
    SITE_URL = f"http://{CURRENT_DOMAINS['main']}"
    INSTANCE_URL = "http://127.0.0.1:8000/"
else:
    SITE_URL = f"https://{CURRENT_DOMAINS['main']}"
    INSTANCE_URL = SITE_URL

SITE_URL_HTTP = SITE_URL if DEBUG else f"https://{CURRENT_DOMAINS['main']}"

# Prince server configuration
PRINCE_SERVER_URL = env("PRINCE_SERVER_URL", default="")
if not DEBUG and not PRINCE_SERVER_URL:
    PRINCE_SERVER_URL = str(BASE_DIR)
# /usr/src/app/backend (for getting images using PrinceXML in container)

# App configuration
DEFAULT_AUTO_FIELD = "django.db.models.BigAutoField"
DATA_UPLOAD_MAX_NUMBER_FIELDS = 2500
PAGE_SIZE = 24
USER_LIST_PAGE_SIZE = 250
FILE_UPLOAD_PERMISSIONS = None  # Use default operating system file permissions

# URL Configuration - No trailing slashes (REST API best practice)
APPEND_SLASH = False

# endregion ========================================================================================

# region Internationalization ==========================================================
TIME_ZONE = "Australia/Perth"
LANGUAGE_CODE = "en-au"
USE_I18N = True
USE_TZ = True

# endregion ========================================================================================

# region Media, Roots and Storage =====================================================
ROOT_URLCONF = "config.urls"
STATIC_URL = "/static/"
STATIC_ROOT = os.path.join(BASE_DIR, "staticfiles")
MEDIA_URL = "/files/"
MEDIA_ROOT = os.path.join(BASE_DIR, "files")
STORAGES = {
    "default": {
        "BACKEND": "django.core.files.storage.FileSystemStorage",
    },
    "staticfiles": {
        "BACKEND": "django.contrib.staticfiles.storage.StaticFilesStorage",
    },
}

# endregion ========================================================================================

# region Email Config =========================================================
# Email backend — can be overridden via EMAIL_BACKEND env var.
# Default: SMTP relay (internal mail-relay.lan.fyi)
# For development: set EMAIL_BACKEND=django.core.mail.backends.console.EmailBackend
if env("EMAIL_BACKEND", default=""):
    EMAIL_BACKEND = env("EMAIL_BACKEND")
else:
    EMAIL_BACKEND = "django.core.mail.backends.smtp.EmailBackend"

# SMTP relay config
EMAIL_HOST = env("EMAIL_HOST", default="mail-relay.lan.fyi")
EMAIL_PORT = env.int("EMAIL_PORT", default=587)

DEFAULT_FROM_EMAIL = env("DEFAULT_FROM_EMAIL")
ENVELOPE_EMAIL_RECIPIENTS = [env("SPMS_MAINTAINER_EMAIL")]
ENVELOPE_USE_HTML_EMAIL = True

# endregion ========================================================================================

# region Database =============================================================
DATABASES = {"default": dj_database_url.config()}

# Prod database optimisations
if not DEBUG:
    DATABASES["default"].update(
        {
            "CONN_MAX_AGE": 60,  # Connection pooling
            # Replaces any OPTIONS parsed from DATABASE_URL, so set them here
            "OPTIONS": {
                "connect_timeout": 30,
                # Refuse unencrypted database connections
                "sslmode": "require",
                # "read_timeout": 60, # Invalid in this version
                # "write_timeout": 60, # Invalid in this version
            },
        }
    )

# endregion ========================================================================================

# region Auth =========================================================
AUTH_USER_MODEL = "users.User"
AUTHENTICATION_BACKENDS = ("django.contrib.auth.backends.ModelBackend",)
AUTH_PASSWORD_VALIDATORS = [
    {
        "NAME": "django.contrib.auth.password_validation.UserAttributeSimilarityValidator",
    },
    {
        "NAME": "django.contrib.auth.password_validation.MinimumLengthValidator",
    },
    {
        "NAME": "django.contrib.auth.password_validation.CommonPasswordValidator",
    },
    {
        "NAME": "django.contrib.auth.password_validation.NumericPasswordValidator",
    },
]

# endregion ========================================================================================

# region CORS, CSRF and Hosts =========================================================

# Allowed hosts configuration
if DEBUG:
    ALLOWED_HOSTS = ["127.0.0.1", "localhost", "127.0.0.1:3000", "127.0.0.1:8000"]
else:
    ALLOWED_HOSTS = list(set(CURRENT_DOMAINS.values()))

# Remove duplicates
ALLOWED_HOSTS = list(set(ALLOWED_HOSTS))

# CSRF trusted origins
if DEBUG:
    CSRF_TRUSTED_ORIGINS = [
        "http://127.0.0.1:3000",
        "http://127.0.0.1:8000",
        "http://127.0.0.1",
    ]
else:
    CSRF_TRUSTED_ORIGINS = [f"https://{domain}" for domain in CURRENT_DOMAINS.values()]

# Cookie names are set per environment so staging and production cookies on the
# shared parent domain (.dbca.wa.gov.au) cannot overwrite each other.
#
# The session and CSRF cookies are host-only and carry the __Host- prefix in
# staging and production: browsers then reject them unless they are Secure, have
# Path=/ and have no Domain attribute, so a sibling subdomain neither receives
# them nor can set or overwrite them. The profiles host cannot read the CSRF
# cookie; it takes the token from the JSON body of the users/log-in GET and
# sends it in the X-CSRFToken header. Development runs on plain http, where
# browsers refuse __Host- cookies, so it keeps unprefixed names.
#
# The CSRF header name (X-CSRFToken) is the same everywhere.
CSRF_COOKIE_NAMES = {
    "development": "spms_dev_csrf",
    "staging": "__Host-spms_test_csrf",
    "production": "__Host-spmscsrf",
}
CSRF_COOKIE_NAME = CSRF_COOKIE_NAMES.get(ENVIRONMENT, "spmscsrf")

SESSION_COOKIE_NAMES = {
    "development": "spms_dev_sessionid",
    "staging": "__Host-spms_test_sessionid",
    "production": "__Host-spms_sessionid",
}
SESSION_COOKIE_NAME = SESSION_COOKIE_NAMES.get(ENVIRONMENT, "spms_sessionid")
# Former parent-domain session cookie for this environment, expired and
# invalidated when presented. Each environment retires only its own name, so
# a visit to staging never clears the production cookie, or the reverse.
LEGACY_SESSION_COOKIE_NAMES_BY_ENVIRONMENT = {
    "staging": ["spms_test_sessionid"],
    "production": ["spms_sessionid"],
}
LEGACY_SESSION_COOKIE_NAMES = (
    [] if DEBUG else LEGACY_SESSION_COOKIE_NAMES_BY_ENVIRONMENT.get(ENVIRONMENT, [])
)
LEGACY_SESSION_COOKIE_DOMAIN = ".dbca.wa.gov.au"
# Former parent-domain CSRF cookie for this environment, expired when presented.
# Scoped per environment in the same way as the session cookie names.
LEGACY_CSRF_COOKIE_NAMES_BY_ENVIRONMENT = {
    "staging": ["spms_test_csrf"],
    "production": ["spmscsrf"],
}
LEGACY_CSRF_COOKIE_NAMES = (
    [] if DEBUG else LEGACY_CSRF_COOKIE_NAMES_BY_ENVIRONMENT.get(ENVIRONMENT, [])
)
# Origins allowed to make cross-origin requests. Matches the CSRF trusted origins.
# With REQUEST_ORIGIN_ENFORCE off, unlisted origins are logged but still served.
REQUEST_ORIGIN_ALLOWLIST = list(CSRF_TRUSTED_ORIGINS)
REQUEST_ORIGIN_ENFORCE = env.bool("REQUEST_ORIGIN_ENFORCE", default=False)

CORS_ALLOW_CREDENTIALS = True
CORS_ALLOW_METHODS = [
    "GET",
    "POST",
    "OPTIONS",
    "PUT",
    "PATCH",
    "DELETE",
]
CORS_ALLOW_HEADERS = [
    "X-CSRFToken",
    "Content-Type",
    "Authorization",
]

if DEBUG:
    CORS_ALLOWED_ORIGIN_REGEXES = [
        r"^http://127\.0\.0\.1:3000$",
    ]
# else: # handled by nginx
#     if not hasattr(globals(), "_CORS_CONFIGURED"):
#         CORS_ALLOWED_ORIGINS = [f"https://{domain}" for domain in ALLOWED_HOSTS]
#         print(f"DEBUG: CORS_ALLOWED_ORIGINS = {CORS_ALLOWED_ORIGINS}")
#         globals()["_CORS_CONFIGURED"] = True


if not DEBUG:
    # Secure cookie configuration for staging and production
    # No SESSION_COOKIE_DOMAIN: the session cookie must stay host-only (__Host-).
    SESSION_COOKIE_PATH = "/"
    # No CSRF_COOKIE_DOMAIN: the CSRF cookie must stay host-only (__Host-).
    CSRF_COOKIE_PATH = "/"

    # Both SPMS hosts share the .dbca.wa.gov.au site, so Lax cookies should still flow
    # between them while being withheld from requests initiated by other sites
    CSRF_COOKIE_SAMESITE = "Lax"
    SESSION_COOKIE_SAMESITE = "Lax"

    # Security settings
    CSRF_COOKIE_SECURE = True
    SESSION_COOKIE_SECURE = True

    # HTTPS redirects and HSTS are handled by Fastly. TLS ends before the cluster,
    # so Django sees plain HTTP and SECURE_SSL_REDIRECT would cause a redirect loop.
    # SECURE_SSL_REDIRECT = True
    # SECURE_HSTS_SECONDS = 31536000  # 1 year
    # SECURE_HSTS_INCLUDE_SUBDOMAINS = True
    # SECURE_HSTS_PRELOAD = True
    SECURE_CONTENT_TYPE_NOSNIFF = True
    SECURE_BROWSER_XSS_FILTER = True
    X_FRAME_OPTIONS = "DENY"

# endregion ========================================================================================

# region Application definitions ======================================================
SYSTEM_APPS = [
    "django.contrib.admin",
    "django.contrib.auth",
    "django.contrib.contenttypes",
    "django.contrib.postgres",
    "django.contrib.sessions",
    "django.contrib.messages",
    "django.contrib.staticfiles",
]

THIRD_PARTY_APPS = [
    "rest_framework",
    "corsheaders",
]


CUSTOM_APPS = [
    "quotes.apps.QuotesConfig",
    "common.apps.CommonConfig",
    "users.apps.UsersConfig",
    "contacts.apps.ContactsConfig",
    "medias.apps.MediasConfig",
    "agencies.apps.AgenciesConfig",
    "categories.apps.CategoriesConfig",
    "locations.apps.LocationsConfig",
    "projects.apps.ProjectsConfig",
    "communications.apps.CommunicationsConfig",
    "documents.apps.DocumentsConfig",
    "adminoptions.apps.AdminoptionsConfig",
    "caretakers.apps.CaretakersConfig",
]

INSTALLED_APPS = SYSTEM_APPS + THIRD_PARTY_APPS + CUSTOM_APPS

MIDDLEWARE = [
    "config.middleware.OriginAllowListMiddleware",
    "corsheaders.middleware.CorsMiddleware",
    "django.middleware.security.SecurityMiddleware",
    "whitenoise.middleware.WhiteNoiseMiddleware",
    "config.middleware.MediaCacheMiddleware",
    "django.contrib.sessions.middleware.SessionMiddleware",
    "django.contrib.auth.middleware.AuthenticationMiddleware",
    "config.middleware.LegacySessionCookieMiddleware",
    "config.middleware.LegacyCsrfCookieMiddleware",
    "config.middleware.ApiResponseAuditMiddleware",
    "config.dbca_middleware.DBCAMiddleware",
    "django.middleware.common.CommonMiddleware",
    "django.middleware.csrf.CsrfViewMiddleware",
    "django.contrib.messages.middleware.MessageMiddleware",
    "django.middleware.clickjacking.XFrameOptionsMiddleware",
]

TEMPLATES = [
    {
        "BACKEND": "django.template.backends.django.DjangoTemplates",
        "DIRS": [os.path.join(BASE_DIR, "templates")],
        "APP_DIRS": True,
        "OPTIONS": {
            "context_processors": [
                "django.template.context_processors.debug",
                "django.template.context_processors.request",
                "django.contrib.auth.context_processors.auth",
                "django.contrib.messages.context_processors.messages",
            ],
        },
    },
]

WSGI_APPLICATION = "config.wsgi.application"

# endregion ========================================================================================

# region Cache Configuration ======================================================
# Import cache keys, TTL values, and Redis availability flag
from config.cache_settings import (  # noqa: E402, F401
    CACHE_KEYS,
    CACHE_TTL,
    CACHES,
    REDIS_AVAILABLE,
)

# endregion ========================================================================================

# region Logs and Tracking =======================================================================
# Initialise logger early for use in configuration
LOGGER = logging.getLogger(__name__)

# endregion ========================================================================================

# region REST Framework Configuration =============================================
REST_FRAMEWORK = {
    "DEFAULT_PERMISSION_CLASSES": [
        "rest_framework.permissions.IsAuthenticated",
    ],
    "DEFAULT_AUTHENTICATION_CLASSES": [
        "rest_framework.authentication.SessionAuthentication",
    ],
    # Throttle configuration (always present, but only enforced if Redis is available)
    "DEFAULT_THROTTLE_CLASSES": [
        "rest_framework.throttling.AnonRateThrottle",
        "rest_framework.throttling.UserRateThrottle",
    ],
    "DEFAULT_THROTTLE_RATES": {
        # General API rate limits
        "anon": "2000/hour",  # Anonymous users per IP (public staff profiles, etc.)
        "user": "5000/hour",  # Authenticated users (normal usage)
        # Specific endpoint rate limits (use custom throttle classes)
        "burst": "60/minute",  # Burst protection for rapid requests
        "login": "5/minute",  # Login attempts (prevents brute force)
        "password_reset": "3/hour",  # Password reset requests
    },
    # Reverse proxy support — tells DRF to read the real client IP from
    # X-Forwarded-For instead of REMOTE_ADDR (which would be the proxy's IP).
    # Set to the number of proxies in front of Django (typically 1 for nginx/ALB).
    "NUM_PROXIES": 1,
    # Translates file validation failures raised in model.save() into 400s
    # instead of letting them surface as 500s.
    "EXCEPTION_HANDLER": "config.exception_handlers.api_exception_handler",
}

# Log throttling status based on Redis availability
if REDIS_AVAILABLE:
    LOGGER.info("THROTTLING: Rate limiting ENABLED (Redis available)")
else:
    # Throttling configuration is present but won't be enforced without Redis
    LOGGER.info(
        "THROTTLING: Rate limiting DISABLED (Redis unavailable - throttling requires cache backend)"
    )

# endregion ========================================================================================

# region Sentry Configuration =====================================================
# Initialise Sentry only if SENTRY_URL is provided (optional)
SENTRY_URL = env("SENTRY_URL", default=None)
if ENVIRONMENT != "development" and SENTRY_URL:
    try:
        sentry_sdk.init(
            environment=ENVIRONMENT,
            dsn=SENTRY_URL,
            traces_sample_rate=1.0,
            # Profile while a traced request runs (sentry-sdk 3 replacement for
            # profiles_sample_rate).
            profile_session_sample_rate=1.0,
            profile_lifecycle="trace",
        )
    except Exception as e:
        # Log warning but don't crash if Sentry DSN is invalid
        # This allows the application to start even with misconfigured Sentry
        import warnings

        warnings.warn(f"Failed to initialize Sentry: {e}. Continuing without Sentry.")


class ColoredFormatter(logging.Formatter):
    def color_string(self, string, color):
        colors = {
            "blue": "\033[94m",
            "cyan": "\033[96m",
            "green": "\033[92m",
            "white": "\033[97m",
            "yellow": "\033[93m",
            "red": "\033[91m",
        }
        ft = f"{colors[color]}{string}\033[0m"
        return ft

    def format(self, record: LogRecord) -> str:
        log_message = super().format(record)
        level = ""
        time = self.formatTime(record, "%d-%m-%Y @ %H:%M:%S")
        traceback = ""
        # time = self.formatTime(record, "%Y-%m-%d %H:%M:%S")

        if record.levelname == "DEBUG" or record.levelname == "INFO":
            level = self.color_string(f"[{record.levelname}] {record.message}", "white")
            self.color_string(log_message, "white")
        elif record.levelname == "WARNING":
            level = self.color_string(
                f"[{record.levelname}] {record.message}", "yellow"
            )
            self.color_string(log_message, "white")
        elif record.levelname == "ERROR":
            level = self.color_string(f"[{record.levelname}] {record.message}", "red")
            self.color_string(log_message, "white")

        if record.levelname == "ERROR":
            traceback += f"{record.exc_text}"

        if len(traceback) > 1 and traceback != "None":
            return f"{self.color_string(time, 'blue')} {level}\n{traceback}"
        else:
            return f"{self.color_string(time, 'blue')} {level}"


LOGGING = {
    "version": 1,
    "disable_existing_loggers": False,
    "formatters": {
        "colored": {
            "()": "config.settings.ColoredFormatter",
        },
    },
    "handlers": {
        "console": {
            "level": "INFO",
            "class": "logging.StreamHandler",
            "formatter": "colored",
            "filters": [],
        }
    },
    "loggers": {
        logger_name: {
            "handlers": ["console"],
            "level": "WARNING",
            "propagate": False,
        }
        for logger_name in (
            "django",
            "django.request",
            "django.db.backends",
            "django.template",
            "core",
        )
    },
    "root": {
        "level": "DEBUG",
        "handlers": ["console"],
    },
}

# endregion ========================================================================================

# region Django Debug Toolbar (Development Only) ======================================
if DEBUG:
    # Internal IPs for Debug Toolbar
    INTERNAL_IPS = [
        "127.0.0.1",
        "localhost",
    ]

# endregion ========================================================================================
