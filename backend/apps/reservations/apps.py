from django.apps import AppConfig


class ReservationsConfig(AppConfig):
    name = "apps.reservations"

    def ready(self):
        from . import services  # noqa: F401  (registers the expiry handler)
