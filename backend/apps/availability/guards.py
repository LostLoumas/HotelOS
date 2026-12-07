from apps.core.errors import DomainError
from apps.rooms.models import Room

from .services import business_date


def guard_room_change(room: Room, data: dict) -> None:
    """A room with stays ahead cannot quietly leave the inventory those stays rely on."""
    leaving = data.get("service_state") == Room.ServiceState.OUT_OF_SERVICE
    moving = "category" in data and data["category"].pk != room.category_id
    if not (leaving or moving):
        return
    today = business_date(room.hotel)
    ahead = room.allocations.filter(released_at__isnull=True).exclude(kind="block")
    if any(a.stay.upper > today for a in ahead):
        raise DomainError(
            "room_has_bookings", "Move this room's stays to another room first.", status=409
        )
