from django.apps import AppConfig


class HousekeepingConfig(AppConfig):
    name = "apps.housekeeping"

    def ready(self):
        from . import services  # noqa: F401  (listens for departures)
