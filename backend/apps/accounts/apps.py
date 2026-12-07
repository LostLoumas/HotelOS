from django.apps import AppConfig
from django.db.models.signals import post_migrate


def _sync(sender, **kwargs):
    from .services import sync_catalog

    sync_catalog()


class AccountsConfig(AppConfig):
    name = "apps.accounts"

    def ready(self):
        from . import emails, schema  # noqa: F401  (register handlers and schema extension)

        post_migrate.connect(_sync, sender=self)
