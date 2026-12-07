from django.core.exceptions import ImproperlyConfigured

from .base import *

missing = [
    name
    for name in ("SECRET_KEY", "JWT_SIGNING_KEY", "FIELD_ENCRYPTION_KEYS", "REDIS_URL")
    if not globals()[name]
]
if not env("NUM_PROXIES"):
    missing.append("NUM_PROXIES")
if missing:
    raise ImproperlyConfigured(f"Missing required settings: {', '.join(missing)}")

SECURE_PROXY_SSL_HEADER = ("HTTP_X_FORWARDED_PROTO", "https")
SECURE_HSTS_SECONDS = 31536000
SECURE_HSTS_INCLUDE_SUBDOMAINS = True
SECURE_SSL_REDIRECT = True
# Health checks come from inside the network, over plain HTTP.
SECURE_REDIRECT_EXEMPT = [r"^api/v1/health/"]
# Preloading is left off on purpose: browsers take months to forget it.
SILENCED_SYSTEM_CHECKS = ["security.W021"]
EMAIL_BACKEND = "django.core.mail.backends.smtp.EmailBackend"
EMAIL_HOST = env("EMAIL_HOST")
EMAIL_PORT = int(env("EMAIL_PORT", "587"))
EMAIL_HOST_USER = env("EMAIL_HOST_USER")
EMAIL_HOST_PASSWORD = env("EMAIL_HOST_PASSWORD")
EMAIL_USE_TLS = True
PAYMENTS_ALLOW_FAKE = False
FISCAL_ALLOW_FAKE = False
