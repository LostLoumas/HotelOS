from datetime import date

from django.db import transaction
from django.utils import timezone

from apps.audit import services as audit
from apps.availability import services as availability
from apps.availability.models import RoomAllocation
from apps.core.errors import DomainError
from apps.reservations import stay
from apps.reservations.models import Status as StayStatus
from apps.rooms.models import Room

from .models import Task, TaskEvent

OPEN = (Task.Status.PENDING, Task.Status.IN_PROGRESS)
MOVES = {
    Task.Status.PENDING: {Task.Status.IN_PROGRESS, Task.Status.DONE},
    Task.Status.IN_PROGRESS: {Task.Status.PENDING, Task.Status.DONE},
}


def _set_room(room_id, status: str) -> None:
    Room.objects.filter(pk=room_id).update(housekeeping_status=status, updated_at=timezone.now())


def _event(task: Task, actor, before: str, note: str = "") -> None:
    TaskEvent.objects.create(
        task=task, actor=actor, from_status=before, to_status=task.status, note=note[:500]
    )


def _open_task(room: Room, day: date, kind: str, actor, **extra) -> tuple[Task, bool]:
    task, created = Task.objects.get_or_create(
        room=room,
        date=day,
        type=kind,
        status__in=OPEN,
        defaults={"hotel_id": room.hotel_id, "status": Task.Status.PENDING, **extra},
    )
    if created:
        _event(task, actor, "")
    return task, created


@transaction.atomic
def create(room: Room, data: dict, actor) -> Task:
    kind = data.pop("type")
    day = data.pop("date")
    task, created = _open_task(room, day, kind, actor, **data)
    if not created:
        raise DomainError("task_exists", "That task is already planned.", status=409)
    if kind in (Task.Type.DEPARTURE, Task.Type.DEEP):
        _set_room(room.id, Room.Housekeeping.DIRTY)
    return task


@stay.on_departure
def room_vacated(room: Room, day: date, actor) -> None:
    arriving = availability.live(
        RoomAllocation.objects.filter(room=room, kind=RoomAllocation.Kind.BOOKING)
    ).filter(stay__startswith=day, reservation_room__status=StayStatus.CONFIRMED)
    priority = Task.Priority.HIGH if arriving.exists() else Task.Priority.NORMAL
    _open_task(room, day, Task.Type.DEPARTURE, actor, priority=priority)
    # A stayover clean is pointless once the guest has gone.
    for task in Task.objects.filter(room=room, type=Task.Type.STAYOVER, status__in=OPEN):
        task.delete()


@transaction.atomic
def schedule(hotel, day: date, actor) -> int:
    """Plan the day: a stayover clean for guests staying on, and any dirty room left unplanned."""
    today = availability.business_date(hotel)
    if day < today:
        raise DomainError("invalid_dates", "Plan today or later.")
    bookings = availability.live(
        RoomAllocation.objects.filter(hotel=hotel, kind=RoomAllocation.Kind.BOOKING)
    ).filter(stay__contains=day)
    wanted = [StayStatus.CHECKED_IN] if day == today else [StayStatus.CHECKED_IN, "confirmed"]
    created = 0
    for allocation in bookings.filter(
        reservation_room__status__in=wanted, stay__startswith__lt=day
    ).select_related("room"):
        created += _open_task(allocation.room, day, Task.Type.STAYOVER, actor)[1]
    if day == today:
        occupied = stay.occupied_rooms(hotel.id)
        planned = set(
            Task.objects.filter(hotel=hotel, status__in=OPEN).values_list("room_id", flat=True)
        )
        for room in Room.objects.filter(
            hotel=hotel, housekeeping_status=Room.Housekeeping.DIRTY
        ).exclude(id__in=[*occupied, *planned]):
            created += _open_task(room, day, Task.Type.DEPARTURE, actor)[1]
    audit.record(
        "housekeeping.scheduled",
        actor=actor,
        hotel_id=hotel.id,
        changes={"date": day, "tasks": created},
    )
    return created


def _locked(hotel_id, pk) -> Task:
    task = Task.objects.select_for_update().filter(pk=pk, hotel_id=hotel_id).first()
    if not task:
        raise DomainError("not_found", "Task not found.", status=404)
    return task


@transaction.atomic
def progress(hotel_id, pk, status: str, note: str, actor) -> Task:
    task = _locked(hotel_id, pk)
    if "housekeeping.manage" not in actor.permission_codes and task.assignee_id not in (
        None,
        actor.id,
    ):
        raise DomainError("permission_denied", "This task is someone else's.", status=403)
    before = task.status
    if status not in MOVES.get(before, ()):
        raise DomainError("invalid_status", f"Not possible while {before}.", status=409)
    task.status = status
    if not task.assignee_id and status != Task.Status.PENDING:
        task.assignee = actor
    task.save(update_fields=["status", "assignee", "updated_at"])
    if status == Task.Status.IN_PROGRESS:
        _set_room(task.room_id, Room.Housekeeping.CLEANING)
    elif status == Task.Status.DONE:
        _set_room(task.room_id, Room.Housekeeping.CLEAN)
    else:
        _set_room(task.room_id, Room.Housekeeping.DIRTY)
    _event(task, actor, before, note)
    return task


@transaction.atomic
def inspect(hotel_id, pk, passed: bool, note: str, actor) -> Task:
    task = _locked(hotel_id, pk)
    before = task.status
    if before != Task.Status.DONE:
        raise DomainError("invalid_status", "Only a finished room can be inspected.", status=409)
    task.status = Task.Status.INSPECTED if passed else Task.Status.PENDING
    if (
        not passed
        and Task.objects.filter(
            room_id=task.room_id, date=task.date, type=task.type, status__in=OPEN
        ).exists()
    ):
        raise DomainError("task_exists", "That task is already planned.", status=409)
    task.save(update_fields=["status", "updated_at"])
    _set_room(task.room_id, Room.Housekeeping.INSPECTED if passed else Room.Housekeeping.DIRTY)
    _event(task, actor, before, note)
    return task


def board(hotel) -> list[dict]:
    """Every room's operational status today. No guest names: housekeeping does not need them."""
    today = availability.business_date(hotel)
    live = availability.live(RoomAllocation.objects.filter(hotel=hotel))
    covering = {}
    for allocation in live.filter(stay__contains=today):
        covering.setdefault(allocation.room_id, set()).add(allocation.kind)
    occupied = stay.occupied_rooms(hotel.id)
    result = []
    for room in Room.objects.filter(hotel=hotel).select_related("category"):
        kinds = covering.get(room.id, set())
        if room.service_state == Room.ServiceState.OUT_OF_SERVICE:
            status = "out_of_service"
        elif RoomAllocation.Kind.BLOCK in kinds:
            status = "maintenance"
        elif room.id in occupied:
            status = "occupied"
        elif room.housekeeping_status in (Room.Housekeeping.DIRTY, Room.Housekeeping.CLEANING):
            status = "cleaning"
        elif RoomAllocation.Kind.BOOKING in kinds:
            status = "reserved"
        else:
            status = "available"
        line = occupied.get(room.id)
        result.append(
            {
                "id": room.id,
                "number": room.number,
                "floor": room.floor,
                "category": room.category.code,
                "status": status,
                "housekeeping_status": room.housekeeping_status,
                "departing": bool(line and line.check_out <= today),
            }
        )
    return result
