from django.apps import AppConfig


class PaymentsConfig(AppConfig):
    name = "apps.payments"

    def ready(self):
        from . import services  # noqa: F401  (registers the webhook handler)
