from django.apps import AppConfig


class InvoicingConfig(AppConfig):
    name = "apps.invoicing"

    def ready(self):
        from . import services  # noqa: F401  (registers handlers and the go-live check)
