import os
from pathlib import Path

import dj_database_url

BASE_DIR = Path(__file__).resolve().parents[2]


def env(name: str, default: str = "") -> str:
    return os.environ.get(name, default)


def env_list(name: str, default: str) -> list[str]:
    return [item.strip() for item in env(name, default).split(",") if item.strip()]


DEBUG = False
SECRET_KEY = env("SECRET_KEY")
JWT_SIGNING_KEY = env("JWT_SIGNING_KEY")
# "key_id:base64(32 bytes)", newest first. Old keys stay listed until data is re-encrypted.
FIELD_ENCRYPTION_KEYS = env_list("FIELD_ENCRYPTION_KEYS", "")

ALLOWED_HOSTS = env_list("ALLOWED_HOSTS", "localhost,127.0.0.1")
FRONTEND_URL = env("FRONTEND_URL", "http://localhost:3000")
CSRF_TRUSTED_ORIGINS = env_list("CSRF_TRUSTED_ORIGINS", FRONTEND_URL)

INSTALLED_APPS = [
    "django.contrib.contenttypes",
    "django.contrib.auth",
    "django.contrib.postgres",
    "rest_framework",
    "drf_spectacular",
    "apps.core",
    "apps.audit",
    "apps.localization",
    "apps.hotels",
    "apps.accounts",
    "apps.rooms",
    "apps.availability",
    "apps.guests",
    "apps.taxation",
    "apps.services",
    "apps.pricing",
    "apps.payments",
    "apps.invoicing",
    "apps.website",
    "apps.reservations",
    "apps.notifications",
    "apps.maintenance",
    "apps.housekeeping",
    "apps.privacy",
    "apps.analytics",
]

MIDDLEWARE = [
    "django.middleware.security.SecurityMiddleware",
    "apps.core.middleware.RequestContextMiddleware",
    "django.middleware.common.CommonMiddleware",
    "django.middleware.csrf.CsrfViewMiddleware",
    "django.middleware.clickjacking.XFrameOptionsMiddleware",
]

ROOT_URLCONF = "config.urls"
WSGI_APPLICATION = "config.wsgi.application"
APPEND_SLASH = False
TEMPLATES = []

DATABASES = {
    "default": dj_database_url.config(
        default="postgresql://hotelos:hotelos@127.0.0.1:54329/hotelos", conn_max_age=60
    )
}
DEFAULT_AUTO_FIELD = "django.db.models.BigAutoField"

AUTH_USER_MODEL = "accounts.User"
PASSWORD_HASHERS = ["django.contrib.auth.hashers.Argon2PasswordHasher"]
AUTH_PASSWORD_VALIDATORS = [
    {
        "NAME": "django.contrib.auth.password_validation.MinimumLengthValidator",
        "OPTIONS": {"min_length": 12},
    },
    {"NAME": "django.contrib.auth.password_validation.CommonPasswordValidator"},
    {"NAME": "django.contrib.auth.password_validation.NumericPasswordValidator"},
    {"NAME": "django.contrib.auth.password_validation.UserAttributeSimilarityValidator"},
]
PASSWORD_RESET_TIMEOUT = 60 * 60 * 24

USE_TZ = True
TIME_ZONE = "UTC"
LANGUAGE_CODE = "en"

REDIS_URL = env("REDIS_URL")
if REDIS_URL:
    CACHES = {
        "default": {
            "BACKEND": "django.core.cache.backends.redis.RedisCache",
            "LOCATION": REDIS_URL,
        }
    }
else:
    CACHES = {"default": {"BACKEND": "django.core.cache.backends.locmem.LocMemCache"}}

# The pretend payment gateway. Development and tests only: it marks payments as paid.
PAYMENTS_ALLOW_FAKE = False
FISCAL_ALLOW_FAKE = False

CELERY_BROKER_URL = REDIS_URL or "memory://"
CELERY_TASK_ALWAYS_EAGER = not REDIS_URL
CELERY_BEAT_SCHEDULE = {
    "dispatch-outbox": {"task": "apps.core.tasks.dispatch_outbox", "schedule": 30.0},
    "expire-unpaid": {"task": "apps.reservations.tasks.expire_unpaid", "schedule": 60.0},
    "check-payments": {"task": "apps.payments.tasks.check_open", "schedule": 300.0},
    "check-invoices": {"task": "apps.invoicing.tasks.check_unknown", "schedule": 600.0},
    "release-expired": {"task": "apps.availability.tasks.release_expired", "schedule": 60.0},
    "purge-delivered": {"task": "apps.core.tasks.purge", "schedule": 86400.0},
    "purge-documents": {"task": "apps.privacy.tasks.purge_documents", "schedule": 86400.0},
}

# Without this, Django only emails errors when DEBUG is off, and nothing reaches the server logs.
LOGGING = {
    "version": 1,
    "disable_existing_loggers": False,
    "formatters": {"line": {"format": "%(asctime)s %(levelname)s %(name)s %(message)s"}},
    "handlers": {"console": {"class": "logging.StreamHandler", "formatter": "line"}},
    "root": {"handlers": ["console"], "level": env("LOG_LEVEL", "INFO")},
    "loggers": {"django": {"handlers": ["console"], "level": "INFO", "propagate": False}},
}

# Public room photos. Under /api so that the web app's proxy serves them in development.
MEDIA_ROOT = env("MEDIA_ROOT") or BASE_DIR / "media"
MEDIA_URL = env("MEDIA_URL", "/api/media/")

DEFAULT_FROM_EMAIL = env("DEFAULT_FROM_EMAIL", "HotelOS <no-reply@hotelos.test>")

REST_FRAMEWORK = {
    "DEFAULT_AUTHENTICATION_CLASSES": ["apps.accounts.authentication.JWTAuthentication"],
    # Deny by default: a view without declared permissions is unreachable.
    "DEFAULT_PERMISSION_CLASSES": ["apps.core.permissions.HasPermission"],
    "DEFAULT_RENDERER_CLASSES": ["rest_framework.renderers.JSONRenderer"],
    "DEFAULT_PARSER_CLASSES": ["rest_framework.parsers.JSONParser"],
    "DEFAULT_SCHEMA_CLASS": "drf_spectacular.openapi.AutoSchema",
    "DEFAULT_PAGINATION_CLASS": "apps.core.pagination.CursorPagination",
    "PAGE_SIZE": 50,
    "EXCEPTION_HANDLER": "apps.core.errors.problem_exception_handler",
    # "search", "booking" and "links" guard the public booking pages.
    "DEFAULT_THROTTLE_RATES": {
        "auth": "20/min",
        "public": "120/min",
        "search": "300/min",
        "booking": "60/min",
        "holds": "30/hour",
        "links": "20/min",
    },
    # Reverse proxies that overwrite or append X-Forwarded-For. 0 ignores the header, which
    # a client can forge. The Next.js rewrite passes it through untouched, so it never counts.
    "NUM_PROXIES": int(env("NUM_PROXIES", "0")),
}

SPECTACULAR_SETTINGS = {
    "TITLE": "HotelOS API",
    "VERSION": "1",
    "SERVE_INCLUDE_SCHEMA": False,
    "COMPONENT_SPLIT_REQUEST": True,
    "ENUM_NAME_OVERRIDES": {
        "LocaleEnum": "apps.localization.countries.LOCALE_CHOICES",
        "CurrencyEnum": "apps.core.money.CURRENCY_CHOICES",
        "CountryEnum": "apps.localization.countries.COUNTRY_CHOICES",
        "ReservationStatusEnum": "apps.reservations.models.Status",
        "MaintenanceStatusEnum": "apps.maintenance.models.MaintenanceRequest.Status",
        "PaymentMethodEnum": "apps.payments.models.Method",
        "OnlineMethodEnum": "apps.payments.models.ONLINE_METHODS",
        "ServiceKindEnum": "apps.services.models.Service.Kind",
        "MaintenancePriorityEnum": "apps.maintenance.models.MaintenanceRequest.Priority",
        "TaskPriorityEnum": "apps.housekeeping.models.Task.Priority",
        "TaskTypeEnum": "apps.housekeeping.models.Task.Type",
        "DataRequestTypeEnum": "apps.privacy.models.DataRequest.Type",
        "IdentityDocumentTypeEnum": "apps.guests.models.GuestDocument.Type",
    },
}

ACCESS_TOKEN_SECONDS = 10 * 60
REFRESH_TOKEN_SECONDS = 14 * 24 * 60 * 60
REFRESH_REUSE_GRACE_SECONDS = 10
AUTH_COOKIE_SECURE = True
CSRF_COOKIE_SECURE = True
CSRF_COOKIE_SAMESITE = "Lax"
CSRF_FAILURE_VIEW = "apps.core.errors.csrf_failure"

# Holding any of these makes two-factor authentication mandatory, whatever the role is called.
REQUIRE_2FA_PERMISSIONS = (
    "accounts.manage",
    "roles.manage",
    "hotel.configure",
    "finance.configure",
    "payments.configure",
    "payments.refund",
)
LOGIN_MAX_FAILURES = 5
LOGIN_LOCKOUT_SECONDS = 15 * 60
