"""The front desk: arrivals, departures, no-shows, extensions and the guest register.

Rooms of a group arrive and leave separately, so every action is on one room of a booking and
the booking's status is derived from its rooms.
"""

from collections.abc import Callable
from dataclasses import replace
from datetime import date
from decimal import Decimal

from django.db import transaction
from django.utils import timezone

from apps.audit import services as audit
from apps.availability import services as availability
from apps.availability.models import RoomAllocation
from apps.core import outbox
from apps.core.errors import DomainError
from apps.guests.models import Guest
from apps.payments import services as folios
from apps.pricing import engine
from apps.rooms.models import Room

from . import services
from .models import Reservation, ReservationRoom, RoomGuest, Status

ZERO = Decimal("0.00")
MAX_OCCUPANTS = 20
_departure_handlers: list[Callable] = []


def on_departure(handler):
    """Lets higher layers react, in the same transaction, when a guest leaves a room."""
    _departure_handlers.append(handler)
    return handler


def _line(hotel_id, line_id) -> tuple[Reservation, ReservationRoom]:
    """Locks the booking, so two people at the desk cannot act on it at once."""
    found = ReservationRoom.objects.filter(pk=line_id, hotel_id=hotel_id).first()
    if not found:
        raise DomainError("not_found", "Reservation not found.", status=404)
    reservation = services._locked(hotel_id, found.reservation_id)
    return reservation, ReservationRoom.objects.get(pk=line_id)


def _require(line: ReservationRoom, status: str) -> None:
    if line.status != status:
        raise DomainError("invalid_status", f"Not possible while {line.status}.", status=409)


def _override(actor, wanted: bool, code: str, detail: str) -> None:
    """Refuse, unless a manager deliberately goes ahead."""
    if not wanted:
        raise DomainError(code, detail, status=409)
    if "reservations.override" not in actor.permission_codes:
        raise DomainError("permission_denied", "This needs a manager.", status=403)


def _derive(reservation: Reservation, actor, reason: str) -> None:
    statuses = set(reservation.rooms.values_list("status", flat=True))
    for status in (Status.CHECKED_IN, Status.CONFIRMED, Status.CHECKED_OUT, Status.NO_SHOW):
        if status in statuses:
            break
    before = reservation.status
    reservation.status = status
    reservation.version += 1
    reservation.save(update_fields=["status", "version", "updated_at"])
    if before != status:
        services._history(reservation, before, actor, reason)


def _allocation(line: ReservationRoom) -> RoomAllocation:
    allocation = (
        line.allocations.select_related("room__category").filter(released_at__isnull=True).first()
    )
    if not allocation:
        raise DomainError("no_availability", "The room was released.", status=409)
    return allocation


def occupied_rooms(hotel_id) -> dict:
    """Room id to the stay in it right now."""
    return {
        a.room_id: a.reservation_room
        for a in RoomAllocation.objects.filter(
            hotel_id=hotel_id,
            released_at__isnull=True,
            reservation_room__status=Status.CHECKED_IN,
        ).select_related("reservation_room")
    }


def _booker_in_room(reservation: Reservation, line: ReservationRoom) -> None:
    if not line.occupants.exists():
        RoomGuest.objects.create(line=line, guest_id=reservation.guest_id, is_primary=True)


@transaction.atomic
def check_in(hotel_id, line_id, actor, accept_unready=False) -> Reservation:
    reservation, line = _line(hotel_id, line_id)
    _require(line, Status.CONFIRMED)
    today = availability.business_date(reservation.hotel)
    if today < line.check_in:
        # An early arrival is a change of dates, which prices the extra night.
        raise DomainError("too_early", "This stay has not started yet.", status=409)
    if today >= line.check_out:
        raise DomainError("stay_over", "The departure date has passed.", status=409)
    allocation = _allocation(line)
    room = Room.objects.select_for_update().get(pk=allocation.room_id)
    if room.service_state != Room.ServiceState.IN_SERVICE:
        raise DomainError("room_not_free", "The room is out of service.", status=409)
    if room.id in occupied_rooms(hotel_id):
        raise DomainError("room_occupied", "Someone is still in that room.", status=409)
    if room.housekeeping_status not in (Room.Housekeeping.CLEAN, Room.Housekeeping.INSPECTED):
        _override(actor, accept_unready, "room_not_ready", "The room has not been cleaned.")
    RoomAllocation.objects.filter(pk=allocation.pk).update(pinned=True, updated_at=timezone.now())
    _booker_in_room(reservation, line)
    line.status, line.arrived_at = Status.CHECKED_IN, timezone.now()
    line.save(update_fields=["status", "arrived_at", "updated_at"])
    _derive(reservation, actor, f"room {room.number}")
    audit.record(
        "stay.checked_in",
        actor=actor,
        hotel_id=hotel_id,
        obj=reservation,
        changes={"room": room.number, "unready": accept_unready},
    )
    return reservation


@transaction.atomic
def check_out(hotel_id, line_id, actor, allow_balance=False) -> Reservation:
    reservation, line = _line(hotel_id, line_id)
    _require(line, Status.CHECKED_IN)
    folio = folios.folio_for(hotel_id, reservation, reservation.currency)
    owed = folios.balance(folio)
    # One bill per booking: it is settled when the last room leaves.
    others = reservation.rooms.exclude(pk=line.pk).filter(
        status__in=(Status.CONFIRMED, Status.CHECKED_IN)
    )
    if owed > 0 and not others.exists():
        _override(actor, allow_balance, "balance_due", "There is still money to collect.")
    allocation = _allocation(line)
    today = availability.business_date(reservation.hotel)
    if today < allocation.stay.upper:
        # Leaving early frees the remaining nights. What was charged stays on the bill.
        if today > allocation.stay.lower:
            RoomAllocation.objects.filter(pk=allocation.pk).update(
                stay=availability.stay_range(allocation.stay.lower, today),
                updated_at=timezone.now(),
            )
        else:
            availability.release(RoomAllocation.objects.filter(pk=allocation.pk))
    line.status, line.departed_at = Status.CHECKED_OUT, timezone.now()
    line.save(update_fields=["status", "departed_at", "updated_at"])
    Room.objects.filter(pk=allocation.room_id).update(
        housekeeping_status=Room.Housekeeping.DIRTY, updated_at=timezone.now()
    )
    for handler in _departure_handlers:
        handler(allocation.room, today, actor)
    _derive(reservation, actor, f"room {allocation.room.number}")
    audit.record(
        "stay.checked_out",
        actor=actor,
        hotel_id=hotel_id,
        obj=reservation,
        changes={"room": allocation.room.number, "owed": str(owed)},
    )
    return reservation


@transaction.atomic
def no_show(hotel_id, line_id, actor, waive_penalty=False) -> Reservation:
    reservation, line = _line(hotel_id, line_id)
    _require(line, Status.CONFIRMED)
    today = availability.business_date(reservation.hotel)
    if today < line.check_in:
        raise DomainError("too_early", "This stay has not started yet.", status=409)
    if waive_penalty and "reservations.override" not in actor.permission_codes:
        raise DomainError("permission_denied", "Waiving a penalty needs a manager.", status=403)
    penalty = engine.no_show_penalty(line.snapshots.last().data)
    availability.release(line.allocations.all())
    folio = folios.folio_for(hotel_id, reservation, reservation.currency)
    folios.reverse_charges(folio, line.id, actor)
    if penalty and not waive_penalty:
        folios.post_penalty(folio, line.id, penalty, today, actor)
    line.status = Status.NO_SHOW
    line.save(update_fields=["status", "updated_at"])
    _derive(reservation, actor, "no_show")
    if reservation.status == Status.NO_SHOW:
        outbox.publish("payment.close", {"folio_id": str(folio.id)})
    audit.record(
        "stay.no_show",
        actor=actor,
        hotel_id=hotel_id,
        obj=reservation,
        changes={"penalty": str(penalty), "waived": waive_penalty},
    )
    return reservation


@transaction.atomic
def extend(hotel_id, line_id, check_out: date, actor) -> Reservation:
    """Add nights to a guest in the house, at today's prices. Nights already sold do not change."""
    reservation, line = _line(hotel_id, line_id)
    _require(line, Status.CHECKED_IN)
    hotel = reservation.hotel
    today = availability.business_date(hotel)
    if check_out <= line.check_out or check_out < today:
        raise DomainError("invalid_dates", "Choose a later departure date.")
    snapshot = line.snapshots.last().data
    request = {
        "category": line.category_id,
        "rate_plan": line.rate_plan_id,
        "check_in": line.check_out,
        "check_out": check_out,
        "adults": line.adults,
        "children_ages": line.children_ages,
        "tourist_exempt": line.tourist_exempt,
    }
    stay = services._stay(hotel, request, "")
    stay = replace(
        stay,
        nights_before=(line.check_out - line.check_in).days,
        tourist_nights_before=sum(1 for x in snapshot["lines"] if x["type"] == "tourist_tax"),
    )
    added = engine.price(hotel, stay, today)
    if added["currency"] != reservation.currency:
        raise DomainError("currency_mismatch", "A booking keeps its currency.", status=409)

    availability.lock_categories([line.category_id])
    availability.release_expired([line.category_id])
    allocation = _allocation(line)
    longer = availability.stay_range(allocation.stay.lower, check_out)
    availability.release(RoomAllocation.objects.filter(pk=allocation.pk))
    result = availability.plan(
        allocation.room.category, hotel, [], blocked=[(allocation.room_id, longer)]
    )
    if result is None:
        raise DomainError("room_not_free", "The room is taken on those nights.", status=409)
    availability.apply_moves(result[1])
    RoomAllocation.objects.filter(pk=allocation.pk).update(
        stay=longer, released_at=None, updated_at=timezone.now()
    )

    before = line.check_out
    line.check_out = check_out
    line.save(update_fields=["check_out", "updated_at"])
    merged = {
        **snapshot,
        "check_out": check_out.isoformat(),
        "nights": (check_out - line.check_in).days,
        "lines": [*snapshot["lines"], *added["lines"]],
        "unverified_tax": snapshot["unverified_tax"] or added["unverified_tax"],
        **{
            key: f"{Decimal(snapshot[key]) + Decimal(added[key]):.2f}"
            for key in ("net", "tax", "total")
        },
    }
    services._snapshot(line, merged, "extended")
    folio = folios.folio_for(hotel_id, reservation, reservation.currency)
    folios.post_lines(folio, line.id, added["lines"], actor)
    reservation.version += 1
    reservation.save(update_fields=["version", "updated_at"])
    audit.record(
        "stay.extended",
        actor=actor,
        hotel_id=hotel_id,
        obj=reservation,
        changes={"from": before, "to": check_out, "added": added["total"]},
    )
    return reservation


# ---- guest register -------------------------------------------------------------------------


@transaction.atomic
def register_guest(hotel_id, line_id, data: dict, actor) -> RoomGuest:
    """Add a person to the room, or complete the record of one already there."""
    reservation, line = _line(hotel_id, line_id)
    if line.status not in (Status.CONFIRMED, Status.CHECKED_IN):
        raise DomainError("invalid_status", "The register of this stay is closed.", status=409)
    _booker_in_room(reservation, line)
    data = dict(data)
    guest_id = data.pop("guest_id", None)
    if guest_id:
        occupant = line.occupants.select_related("guest").filter(guest_id=guest_id).first()
        if not occupant:
            raise DomainError("not_found", "That guest is not in this room.", status=404)
        for field, value in data.items():
            setattr(occupant.guest, field, value)
        occupant.guest.save()
    else:
        if line.occupants.count() >= MAX_OCCUPANTS:
            raise DomainError("occupancy_exceeded", "Too many guests.", status=409)
        guest = Guest.objects.create(hotel_id=hotel_id, **data)
        occupant = RoomGuest.objects.create(line=line, guest=guest)
    audit.record("stay.guest_registered", actor=actor, hotel_id=hotel_id, obj=reservation)
    return occupant


@transaction.atomic
def remove_guest(hotel_id, line_id, guest_id, actor) -> None:
    reservation, line = _line(hotel_id, line_id)
    if line.status != Status.CONFIRMED:
        raise DomainError("invalid_status", "Someone who arrived stays on record.", status=409)
    deleted, _ = line.occupants.filter(guest_id=guest_id, is_primary=False).delete()
    if not deleted:
        raise DomainError("not_found", "That guest cannot be removed.", status=404)
    audit.record("stay.guest_removed", actor=actor, hotel_id=hotel_id, obj=reservation)
