from .dev import *

DEBUG = False
EMAIL_BACKEND = "django.core.mail.backends.locmem.EmailBackend"
CACHES = {"default": {"BACKEND": "django.core.cache.backends.locmem.LocMemCache"}}
CELERY_TASK_ALWAYS_EAGER = True
ALLOWED_HOSTS = ["testserver"]
# Lets the test runner empty the audit table between transactional tests.
DATABASES["default"]["OPTIONS"] = {"options": "-c hotelos.allow_audit_truncate=on"}
PAYMENTS_ALLOW_FAKE = True
FISCAL_ALLOW_FAKE = True
