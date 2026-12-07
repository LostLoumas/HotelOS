from django.apps import AppConfig


class ReservationsConfig(AppConfig):
    name = "apps.reservations"

    def ready(self):
        from . import billing, services  # noqa: F401  (registers expiry and payment handlers)
