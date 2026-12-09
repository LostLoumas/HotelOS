from django.apps import AppConfig


class AvailabilityConfig(AppConfig):
    name = "apps.availability"

    def ready(self):
        from apps.rooms import api as rooms

        from .guards import guard_room_change

        rooms.room_change_guards.append(guard_room_change)
