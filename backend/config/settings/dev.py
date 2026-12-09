from .base import *

DEBUG = True
SECRET_KEY = SECRET_KEY or "dev-only-secret-key-never-use-in-production"
JWT_SIGNING_KEY = JWT_SIGNING_KEY or "dev-only-jwt-signing-key-never-use-in-production"
FIELD_ENCRYPTION_KEYS = FIELD_ENCRYPTION_KEYS or [
    "dev:ZGV2LW9ubHktMzItYnl0ZS1maWVsZC1rZXktLS0tLS0="
]
AUTH_COOKIE_SECURE = False
CSRF_COOKIE_SECURE = False
EMAIL_BACKEND = "django.core.mail.backends.console.EmailBackend"
PAYMENTS_ALLOW_FAKE = True
FISCAL_ALLOW_FAKE = True
