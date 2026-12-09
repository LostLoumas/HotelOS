import secrets
import uuid
from datetime import timedelta
from decimal import Decimal

from django.db import transaction
from django.db.models import F
from django.utils import timezone

from apps.audit import services as audit
from apps.availability import services as availability
from apps.availability.models import RoomAllocation
from apps.core import outbox
from apps.core.errors import DomainError
from apps.guests.models import Guest
from apps.hotels.models import Hotel
from apps.payments import services as folios
from apps.payments.models import Folio, Payment
from apps.pricing import engine
from apps.pricing.models import PriceSnapshot, Promotion, Quote, RatePlan
from apps.rooms.models import Room, RoomCategory

from .models import CHANGEABLE, UNCONFIRMED, Reservation, ReservationRoom, Status, StatusHistory

ALPHABET = "23456789ABCDEFGHJKMNPQRSTUVWXYZ"  # no 0/O, 1/I/L
MAX_ADVANCE = timedelta(days=730)
ZERO = Decimal("0.00")

TRANSITIONS = {
    Status.PENDING: {Status.AWAITING_PAYMENT, Status.CONFIRMED, Status.CANCELLED},
    Status.AWAITING_PAYMENT: {Status.CONFIRMED, Status.CANCELLED},
    Status.CONFIRMED: {Status.CHECKED_IN, Status.CANCELLED, Status.NO_SHOW},
    Status.CHECKED_IN: {Status.CHECKED_OUT},
}


def _new_reference() -> str:
    while True:
        reference = "HOS-" + "".join(secrets.choice(ALPHABET) for _ in range(6))
        if not Reservation.objects.filter(reference=reference).exists():
            return reference


def _check_dates(hotel, check_in, check_out) -> None:
    today = availability.business_date(hotel)
    if check_out <= check_in or check_in < today or check_in > today + MAX_ADVANCE:
        raise DomainError("invalid_dates", "Check the arrival and departure dates.")


def _stay(hotel, room: dict, promo_code: str) -> engine.StayRequest:
    try:
        category = RoomCategory.objects.get(pk=room["category"], hotel=hotel)
        plan = RatePlan.objects.select_related("cancellation_policy", "deposit_policy").get(
            pk=room["rate_plan"], hotel=hotel
        )
    except (RoomCategory.DoesNotExist, RatePlan.DoesNotExist):
        raise DomainError("not_found", "Unknown room type or rate.", status=404) from None
    return engine.StayRequest(
        category=category,
        rate_plan=plan,
        check_in=room["check_in"],
        check_out=room["check_out"],
        adults=room["adults"],
        children_ages=tuple(room.get("children_ages", ())),
        services=tuple(
            (uuid.UUID(str(s["service"])), s["quantity"]) for s in room.get("services", ())
        ),
        promo_code=promo_code,
        tourist_exempt=room.get("tourist_exempt", 0),
    )


def price_rooms(hotel, rooms: list[dict], promo_code: str = "") -> dict:
    today = availability.business_date(hotel)
    priced = []
    for room in rooms:
        _check_dates(hotel, room["check_in"], room["check_out"])
        priced.append(engine.price(hotel, _stay(hotel, room, promo_code), today))
    if len({p["currency"] for p in priced}) != 1:
        raise DomainError("currency_mismatch", "All rooms must use one currency.", status=409)
    total = sum((Decimal(p["total"]) for p in priced), ZERO)
    deposit = sum((Decimal(p["deposit"]["amount"]) for p in priced if p["deposit"]), ZERO)
    return {
        "currency": priced[0]["currency"],
        "total": f"{total:.2f}",
        "deposit": f"{deposit:.2f}",
        "unverified_tax": any(p["unverified_tax"] for p in priced),
        "rooms": priced,
    }


def create_quote(hotel, rooms: list[dict], promo_code: str = "") -> Quote:
    result = price_rooms(hotel, rooms, promo_code)
    return Quote.objects.create(
        hotel=hotel,
        request={"rooms": [_jsonable(r) for r in rooms], "promo_code": promo_code},
        result=result,
        currency=result["currency"],
        total=result["total"],
        expires_at=timezone.now() + timedelta(minutes=hotel.settings.hold_minutes),
    )


def _jsonable(room: dict) -> dict:
    return {
        **room,
        "category": str(room["category"]),
        "rate_plan": str(room["rate_plan"]),
        "check_in": room["check_in"].isoformat(),
        "check_out": room["check_out"].isoformat(),
        "services": [
            {"service": str(s["service"]), "quantity": s["quantity"]}
            for s in room.get("services", ())
        ],
    }


def _history(reservation, before: str, actor, reason="") -> None:
    StatusHistory.objects.create(
        reservation=reservation,
        from_status=before,
        to_status=reservation.status,
        actor=actor,
        reason=reason,
    )
    audit.record(
        f"reservation.{reservation.status}",
        actor=actor,
        hotel_id=reservation.hotel_id,
        obj=reservation,
        changes={"from": before, "reason": reason},
    )


def _transition(reservation: Reservation, to: str, actor, reason="") -> None:
    before = reservation.status
    if to not in TRANSITIONS.get(before, ()):
        raise DomainError("invalid_status", f"Not possible while {before}.", status=409)
    reservation.status = to
    reservation.version += 1
    reservation.save()
    reservation.rooms.update(status=to, updated_at=timezone.now())
    _history(reservation, before, actor, reason)


def _notify(reservation: Reservation, kind: str, **details) -> None:
    """The email is sent after the transaction commits, and not at all if it rolls back."""
    if reservation.guest.email:
        outbox.publish(
            "reservation.email",
            {"reservation_id": str(reservation.id), "kind": kind, **details},
        )


def _locked(hotel_id, pk, version=None) -> Reservation:
    reservation = Reservation.objects.select_for_update().filter(pk=pk, hotel_id=hotel_id).first()
    if not reservation:
        raise DomainError("not_found", "Reservation not found.", status=404)
    if version is not None and version != reservation.version:
        raise DomainError("stale", "Someone else changed this reservation.", status=409)
    return reservation


def _snapshot(line: ReservationRoom, priced: dict, reason: str) -> PriceSnapshot:
    version = line.snapshots.count() + 1
    return PriceSnapshot.objects.create(
        hotel_id=line.hotel_id,
        reservation_room=line,
        version=version,
        currency=priced["currency"],
        data=priced,
        total=priced["total"],
        reason=reason,
    )


def _post_charges(reservation: Reservation, actor) -> None:
    folio = folios.folio_for(reservation.hotel_id, reservation, reservation.currency)
    for line in reservation.rooms.all():
        folios.post_lines(folio, line.id, line.snapshots.last().data["lines"], actor)


def _redeem_promotion(hotel, code: str) -> None:
    if not code:
        return
    updated = (
        Promotion.objects.filter(hotel=hotel, code__iexact=code.strip(), is_active=True)
        .exclude(usage_limit__isnull=False, used_count__gte=F("usage_limit"))
        .update(used_count=F("used_count") + 1)
    )
    if not updated:
        raise DomainError("promotion_invalid", "This code does not apply.", status=409)


@transaction.atomic
def create(hotel_id, data: dict, actor) -> Reservation:
    """Price, allocate and record in one transaction: all of it happens or none of it."""
    hotel = Hotel.objects.select_related("settings").get(pk=hotel_id)
    if not hotel.is_configured:
        raise DomainError("setup_required", "Run setup first.", status=409)
    status = data.get("status", Status.CONFIRMED)
    due = None
    if status == Status.PENDING:
        due = timezone.now() + timedelta(minutes=hotel.settings.hold_minutes)
    elif status == Status.AWAITING_PAYMENT:
        due = data.get("payment_due_at")
        if not due or due <= timezone.now():
            raise DomainError("payment_due_required", "Set a future payment deadline.")

    promo_code = data.get("promo_code", "")
    rooms = data["rooms"]
    priced = price_rooms(hotel, rooms, promo_code)
    expected = data.get("expected_total")
    if expected is not None and Decimal(priced["total"]) != expected:
        raise DomainError("price_changed", "The price changed. Check it again.", status=409)

    if guest_id := data.get("guest_id"):
        guest = Guest.objects.filter(pk=guest_id, hotel=hotel).first()
        if not guest:
            raise DomainError("not_found", "Guest not found.", status=404)
    elif data.get("guest"):
        guest = Guest.objects.create(hotel=hotel, **data["guest"])
    else:
        raise DomainError("guest_required", "Say who is staying.")

    reservation = Reservation.objects.create(
        hotel=hotel,
        reference=_new_reference(),
        guest=guest,
        status=status,
        source=data["source"],
        group_name=data.get("group_name", ""),
        locale=data.get("locale") or guest.preferred_locale or hotel.default_locale,
        currency=priced["currency"],
        promo_code=promo_code,
        special_requests=data.get("special_requests", ""),
        payment_due_at=due,
        created_by=actor,
        payment_method=data.get("payment_method", ""),
        terms_accepted_at=data.get("terms_accepted_at"),
    )
    claims = []
    for room, price in zip(rooms, priced["rooms"], strict=True):
        line = ReservationRoom.objects.create(
            hotel=hotel,
            reservation=reservation,
            category_id=room["category"],
            rate_plan_id=room["rate_plan"],
            check_in=room["check_in"],
            check_out=room["check_out"],
            adults=room["adults"],
            children_ages=list(room.get("children_ages", [])),
            tourist_exempt=room.get("tourist_exempt", 0),
            services=_jsonable(room)["services"],
            status=status,
        )
        _snapshot(line, price, "created")
        claims.append(
            availability.Claim(
                line.category,
                availability.stay_range(line.check_in, line.check_out),
                {"reservation_room": line},
            )
        )
    availability.allocate(hotel, claims, RoomAllocation.Kind.BOOKING, due)
    _redeem_promotion(hotel, promo_code)
    _history(reservation, "", actor)
    # The bill exists from the start, so a deposit can be taken before confirmation.
    folios.folio_for(hotel.id, reservation, reservation.currency)
    if status == Status.CONFIRMED:
        _post_charges(reservation, actor)
    if status != Status.PENDING:
        _notify(reservation, status)
    return reservation


@transaction.atomic
def confirm(hotel_id, pk, actor, version=None) -> Reservation:
    reservation = _locked(hotel_id, pk, version)
    if reservation.status not in UNCONFIRMED:
        raise DomainError("invalid_status", "Already decided.", status=409)
    allocations = RoomAllocation.objects.filter(
        reservation_room__reservation=reservation, released_at__isnull=True
    )
    if allocations.count() != reservation.rooms.count():
        raise DomainError("no_availability", "The rooms were released.", status=409)
    allocations.update(expires_at=None, updated_at=timezone.now())
    reservation.payment_due_at = None
    _transition(reservation, Status.CONFIRMED, actor)
    _post_charges(reservation, actor)
    _notify(reservation, Status.CONFIRMED)
    return reservation


def _untouched(reservation: Reservation) -> bool:
    """No room of the booking has arrived, left or failed to show up."""
    return all(line.status in CHANGEABLE for line in reservation.rooms.all())


def penalty_for(reservation: Reservation) -> Decimal:
    if reservation.status != Status.CONFIRMED or not _untouched(reservation):
        return ZERO
    today = availability.business_date(reservation.hotel)
    return sum(
        (
            engine.cancellation_penalty(line.snapshots.last().data, today)
            for line in reservation.rooms.all()
        ),
        ZERO,
    )


@transaction.atomic
def cancel(hotel_id, pk, actor, reason="", waive_penalty=False, version=None) -> Reservation:
    reservation = _locked(hotel_id, pk, version)
    if reservation.status not in CHANGEABLE or not _untouched(reservation):
        raise DomainError("invalid_status", "This booking cannot be cancelled.", status=409)
    if waive_penalty and (not actor or "reservations.override" not in actor.permission_codes):
        raise DomainError("permission_denied", "Waiving a penalty needs a manager.", status=403)
    today = availability.business_date(reservation.hotel)
    was_confirmed = reservation.status == Status.CONFIRMED
    was_pending = reservation.status == Status.PENDING
    penalty = penalty_for(reservation)
    # Only this booking's rooms: a maintenance block on the same room stays in place.
    availability.release(RoomAllocation.objects.filter(reservation_room__reservation=reservation))
    reservation.cancelled_at = timezone.now()
    reservation.cancel_reason = reason[:300]
    reservation.payment_due_at = None
    _transition(reservation, Status.CANCELLED, actor, reason[:300])
    if was_confirmed:
        folio = folios.folio_for(reservation.hotel_id, reservation, reservation.currency)
        for line in reservation.rooms.all():
            folios.reverse_charges(folio, line.id, actor)
        if penalty and not waive_penalty:
            folios.post_penalty(folio, reservation.rooms.first().id, penalty, today, actor)
        if penalty and waive_penalty:
            audit.record(
                "reservation.penalty_waived",
                actor=actor,
                hotel_id=reservation.hotel_id,
                obj=reservation,
                changes={"amount": str(penalty)},
            )
    for folio_id in (
        Folio.objects.filter(
            reservation=reservation,
            payments__status=Payment.Status.PENDING,
            payments__provider_account__isnull=False,
        )
        .values_list("id", flat=True)
        .distinct()
    ):
        # Nobody should be able to finish paying for a cancelled booking.
        outbox.publish("payment.close", {"folio_id": str(folio_id)})
    if not was_pending:
        charged = penalty if was_confirmed and not waive_penalty else ZERO
        _notify(reservation, Status.CANCELLED, penalty=str(charged))
    return reservation


@transaction.atomic
def reinstate(hotel_id, pk) -> Reservation:
    """A payment arrived after the booking expired: book the rooms again if they are still free.

    The only way out of cancelled. Raises when a room is no longer available.
    """
    reservation = _locked(hotel_id, pk)
    if reservation.status != Status.CANCELLED or reservation.cancel_reason != "expired":
        raise DomainError("invalid_status", "This booking cannot be restored.", status=409)
    hotel = Hotel.objects.select_related("settings").get(pk=hotel_id)
    lines = list(reservation.rooms.select_related("category"))
    if min(line.check_in for line in lines) < availability.business_date(hotel):
        raise DomainError("invalid_dates", "The arrival date has passed.", status=409)
    availability.allocate(
        hotel,
        [
            availability.Claim(
                line.category,
                availability.stay_range(line.check_in, line.check_out),
                {"reservation_room": line},
            )
            for line in lines
        ],
        RoomAllocation.Kind.BOOKING,
        None,
    )
    reservation.status = Status.CONFIRMED
    reservation.cancelled_at, reservation.cancel_reason = None, ""
    reservation.version += 1
    reservation.save()
    reservation.rooms.update(status=Status.CONFIRMED, updated_at=timezone.now())
    _history(reservation, Status.CANCELLED, None, "paid_late")
    _post_charges(reservation, None)
    _notify(reservation, Status.CONFIRMED)
    return reservation


@transaction.atomic
def modify_room(hotel_id, line_id, changes: dict, actor, version=None) -> Reservation:
    """Change dates, guests, room type or rate. The stay is priced again at current rates."""
    line = ReservationRoom.objects.filter(pk=line_id, hotel_id=hotel_id).first()
    if not line:
        raise DomainError("not_found", "Reservation not found.", status=404)
    reservation = _locked(hotel_id, line.reservation_id, version)
    line.refresh_from_db()
    if line.status not in CHANGEABLE:
        raise DomainError("invalid_status", "This booking can no longer change.", status=409)
    hotel = reservation.hotel
    room = {
        "category": line.category_id,
        "rate_plan": line.rate_plan_id,
        "check_in": line.check_in,
        "check_out": line.check_out,
        "adults": line.adults,
        "children_ages": line.children_ages,
        "tourist_exempt": line.tourist_exempt,
        "services": line.services,
        **changes,
    }
    _check_dates(hotel, room["check_in"], room["check_out"])
    if reservation.promo_code:
        # The code was already redeemed: give the use back before checking it again.
        Promotion.objects.filter(
            hotel=hotel, code__iexact=reservation.promo_code, used_count__gt=0
        ).update(used_count=F("used_count") - 1)
    stay = _stay(hotel, room, reservation.promo_code)
    priced = engine.price(hotel, stay, availability.business_date(hotel))
    _redeem_promotion(hotel, reservation.promo_code)
    if priced["currency"] != reservation.currency:
        raise DomainError("currency_mismatch", "A booking keeps its currency.", status=409)

    current = line.allocations.filter(released_at__isnull=True).first()
    expires_at = current.expires_at if current else None
    availability.lock_categories([line.category_id, stay.category.id])
    availability.release(line.allocations.all())
    before = {k: str(getattr(line, k)) for k in ("check_in", "check_out", "adults")}
    line.category = stay.category
    line.rate_plan = stay.rate_plan
    line.check_in, line.check_out = stay.check_in, stay.check_out
    line.adults, line.children_ages = stay.adults, list(stay.children_ages)
    line.save()
    availability.allocate(
        hotel,
        [
            availability.Claim(
                stay.category,
                availability.stay_range(stay.check_in, stay.check_out),
                {"reservation_room": line},
                preferred_room=current.room_id if current else None,
                pinned=bool(current and current.pinned),
            )
        ],
        RoomAllocation.Kind.BOOKING,
        expires_at,
    )
    _snapshot(line, priced, "modified")
    reservation.version += 1
    reservation.save(update_fields=["version", "updated_at"])
    if line.status == Status.CONFIRMED:
        folio = folios.folio_for(hotel.id, reservation, reservation.currency)
        folios.reverse_charges(folio, line.id, actor)
        folios.post_lines(folio, line.id, priced["lines"], actor)
    audit.record(
        "reservation.modified",
        actor=actor,
        hotel_id=hotel.id,
        obj=reservation,
        changes=audit.diff(
            before, {k: str(getattr(line, k)) for k in ("check_in", "check_out", "adults")}
        ),
    )
    return reservation


@transaction.atomic
def assign_room(hotel_id, line_id, room_id, actor) -> ReservationRoom:
    """Give the stay a specific room and keep it there."""
    line = ReservationRoom.objects.filter(pk=line_id, hotel_id=hotel_id).first()
    if not line:
        raise DomainError("not_found", "Reservation not found.", status=404)
    reservation = _locked(hotel_id, line.reservation_id)
    line.refresh_from_db()
    if line.status not in CHANGEABLE:
        raise DomainError("invalid_status", "This booking can no longer change.", status=409)
    room = Room.objects.filter(
        pk=room_id, hotel_id=hotel_id, service_state=Room.ServiceState.IN_SERVICE
    ).first()
    if not room:
        raise DomainError("not_found", "Room not found or out of service.", status=404)
    if room.category_id != line.category_id and "reservations.override" not in (
        actor.permission_codes
    ):
        raise DomainError("permission_denied", "Changing room type needs a manager.", status=403)
    availability.lock_categories([line.category_id, room.category_id])
    availability.release_expired([line.category_id, room.category_id])
    allocation = line.allocations.filter(released_at__isnull=True).first()
    if not allocation:
        raise DomainError("no_availability", "The room was released.", status=409)
    availability.release(RoomAllocation.objects.filter(pk=allocation.pk))
    result = availability.plan(
        room.category, reservation.hotel, [], blocked=[(room.id, allocation.stay)]
    )
    if result is None:
        raise DomainError("room_not_free", "That room is taken on those dates.", status=409)
    availability.apply_moves(result[1])
    allocation.room, allocation.pinned, allocation.released_at = room, True, None
    allocation.save()
    audit.record(
        "reservation.room_assigned",
        actor=actor,
        hotel_id=hotel_id,
        obj=reservation,
        changes={"room": room.number},
    )
    return line


def expire_unpaid(ids=None) -> int:
    """Cancel bookings whose payment deadline or hold has passed."""
    overdue = Reservation.objects.filter(status__in=UNCONFIRMED, payment_due_at__lte=timezone.now())
    if ids is not None:
        overdue = overdue.filter(id__in=ids)
    count = 0
    for hotel_id, pk in overdue.values_list("hotel_id", "id"):
        try:
            cancel(hotel_id, pk, None, reason="expired")
            count += 1
        except DomainError:
            continue  # confirmed or cancelled in the meantime
    return count


@availability.on_expired
def _allocations_expired(allocations) -> None:
    line_ids = [a.reservation_room_id for a in allocations if a.reservation_room_id]
    if line_ids:
        expire_unpaid(
            ReservationRoom.objects.filter(id__in=line_ids).values_list("reservation_id", flat=True)
        )
