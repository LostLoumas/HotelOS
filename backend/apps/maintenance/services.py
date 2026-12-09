from datetime import date

from django.db import transaction
from django.utils import timezone

from apps.accounts import staff
from apps.audit import services as audit
from apps.availability import services as availability
from apps.availability.models import RoomAllocation
from apps.core.errors import DomainError

from .models import MaintenanceRequest

CLOSED = (MaintenanceRequest.Status.RESOLVED, MaintenanceRequest.Status.CANCELLED)


@transaction.atomic
def block_room(request: MaintenanceRequest, start: date, end: date, actor) -> RoomAllocation:
    """Take the room out of sale for the nights [start, end), relocating movable stays."""
    request = (
        MaintenanceRequest.objects.select_for_update(of=("self",))
        .select_related("room__category", "hotel")
        .get(pk=request.pk)
    )
    if request.status in CLOSED:
        raise DomainError("invalid_status", "The request is closed.", status=409)
    if end <= start or end <= availability.business_date(request.hotel):
        raise DomainError("invalid_dates", "Check the dates.")
    room, stay = request.room, availability.stay_range(start, end)
    availability.lock_categories([room.category_id])
    availability.release_expired([room.category_id])
    availability.release(request.allocations.all())
    result = availability.plan(room.category, request.hotel, [], blocked=[(room.id, stay)])
    if result is None:
        raise DomainError(
            "room_not_free",
            "Stays in this room cannot be moved elsewhere. Reassign them first.",
            status=409,
        )
    availability.apply_moves(result[1])
    allocation = RoomAllocation.objects.create(
        hotel=request.hotel,
        room=room,
        stay=stay,
        kind=RoomAllocation.Kind.BLOCK,
        maintenance_request=request,
    )
    audit.record(
        "maintenance.blocked",
        actor=actor,
        hotel_id=request.hotel_id,
        obj=request,
        changes={"start": start, "end": end, "moved_stays": len(result[1])},
    )
    return allocation


@transaction.atomic
def unblock_room(request: MaintenanceRequest, actor) -> None:
    if availability.release(request.allocations.all()):
        audit.record("maintenance.unblocked", actor=actor, hotel_id=request.hotel_id, obj=request)


@transaction.atomic
def assign(request: MaintenanceRequest, user_id, actor) -> None:
    people = {u.id: u for u in staff.with_permission(request.hotel_id, "maintenance.work")}
    if user_id and user_id not in people:
        raise DomainError("not_found", "Staff member not found.", status=404)
    request.assignee = people.get(user_id)
    request.save(update_fields=["assignee", "updated_at"])
    audit.record(
        "maintenance.assigned",
        actor=actor,
        hotel_id=request.hotel_id,
        obj=request,
        changes={"assignee": str(user_id or "")},
    )


@transaction.atomic
def set_status(request: MaintenanceRequest, status: str, actor) -> None:
    request.status = status
    request.resolved_at = timezone.now() if status == "resolved" else None
    request.save(update_fields=["status", "resolved_at", "updated_at"])
    if status in CLOSED:
        unblock_room(request, actor)
    audit.record(f"maintenance.{status}", actor=actor, hotel_id=request.hotel_id, obj=request)
