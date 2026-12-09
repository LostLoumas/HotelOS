"""What the public may book. Stricter than the staff path, and never trusts the browser."""

import hashlib
from datetime import timedelta
from decimal import Decimal
from zoneinfo import ZoneInfo

from django.db import transaction
from django.utils import timezone

from apps.availability import services as availability
from apps.availability.models import Hold
from apps.core.errors import DomainError
from apps.pricing.models import Quote, RatePlan
from apps.rooms.models import RoomCategory
from apps.services.models import Service
from apps.website import services as website

from . import billing, services
from .models import CHANGEABLE, Reservation, Status

MAX_ROOMS = 5
MAX_NIGHTS = 30


def require_open(hotel) -> None:
    if hotel.status != "live":
        raise DomainError("booking_closed", "Online booking is not open.", status=409)


def check_dates(hotel, check_in, check_out) -> None:
    now = timezone.now().astimezone(ZoneInfo(hotel.timezone or "UTC"))
    cutoff = hotel.settings.booking_cutoff
    if (
        not 1 <= (check_out - check_in).days <= MAX_NIGHTS
        or check_in < now.date()
        or check_in > now.date() + services.MAX_ADVANCE
        or (cutoff and check_in == now.date() and now.time() > cutoff)
    ):
        raise DomainError("invalid_dates", "Check the arrival and departure dates.")


def check_rooms(hotel, rooms: list[dict]) -> None:
    """Only published room types, public rates and extras sold online."""
    if not 1 <= len(rooms) <= MAX_ROOMS:
        raise DomainError("too_many_rooms", f"Book up to {MAX_ROOMS} rooms online.", status=409)
    unavailable = DomainError("rate_unavailable", "That offer is not available.", status=409)
    for room in rooms:
        check_dates(hotel, room["check_in"], room["check_out"])
        if not RoomCategory.objects.filter(
            pk=room["category"], hotel=hotel, is_published=True
        ).exists():
            raise unavailable
        if not RatePlan.objects.filter(
            pk=room["rate_plan"], hotel=hotel, is_public=True, is_active=True
        ).exists():
            raise unavailable
        wanted = {s["service"] for s in room.get("services", ())}
        sold = Service.objects.filter(
            hotel=hotel, id__in=wanted, bookable_online=True, is_active=True
        ).count()
        if sold != len(wanted):
            raise DomainError("service_unavailable", "That service is not available.", status=409)


def payment_methods(hotel, rooms: list[dict], deposit: str, currency: str) -> list[str]:
    content = website.content_for(hotel)
    options = website.payment_options(content, currency)
    days_ahead = (min(r["check_in"] for r in rooms) - availability.business_date(hotel)).days
    if Decimal(deposit) > 0:
        # A rate with a deposit cannot be secured by promising to pay on arrival.
        options = [m for m in options if m != "at_hotel"]
    if days_ahead <= content.transfer_days:
        options = [m for m in options if m != "bank_transfer"]
    if days_ahead <= billing.VOUCHER_DAYS:
        options = [m for m in options if m != "multibanco"]
    return options


def create_quote(hotel, rooms: list[dict], promo_code: str = "") -> Quote:
    require_open(hotel)
    check_rooms(hotel, rooms)
    return services.create_quote(hotel, rooms, promo_code)


def _digest(token: str) -> str:
    return hashlib.sha256(token.encode()).hexdigest()


def live_quote(hotel, quote_id) -> Quote:
    quote = Quote.objects.filter(pk=quote_id, hotel=hotel, expires_at__gt=timezone.now()).first()
    if not quote:
        raise DomainError("quote_expired", "Check the price again.", status=409)
    return quote


def create_hold(hotel, rooms: list[dict]) -> tuple[Hold, str]:
    require_open(hotel)
    check_rooms(hotel, rooms)
    categories = RoomCategory.objects.in_bulk([r["category"] for r in rooms])
    return availability.create_hold(
        hotel, [(categories[r["category"]], r["check_in"], r["check_out"]) for r in rooms]
    )


def release_hold(hotel, token: str) -> None:
    hold = Hold.objects.filter(hotel=hotel, token_hash=_digest(token)).first()
    if hold:
        availability.release_hold(hold)


@transaction.atomic
def book(hotel, token: str, quote: Quote, rooms: list[dict], data: dict) -> Reservation:
    """Turn a held selection into a reservation. Price and availability are checked again."""
    require_open(hotel)
    check_rooms(hotel, rooms)
    expired = DomainError("hold_expired", "Your rooms are no longer held.", status=409)
    hold = (
        Hold.objects.select_for_update()
        .filter(
            hotel=hotel,
            token_hash=_digest(token),
            status=Hold.Status.ACTIVE,
            expires_at__gt=timezone.now(),
        )
        .first()
    )
    if not hold:
        raise expired
    held = sorted(
        (a.room.category_id, a.stay.lower, a.stay.upper)
        for a in hold.allocations.filter(released_at__isnull=True).select_related("room")
    )
    if held != sorted((r["category"], r["check_in"], r["check_out"]) for r in rooms):
        raise expired

    method = data["payment_method"]
    if method not in payment_methods(hotel, rooms, quote.result["deposit"], quote.currency):
        raise DomainError("payment_method", "Choose another way to pay.", status=409)
    status, due = Status.CONFIRMED, None
    if method == "bank_transfer":
        status = Status.AWAITING_PAYMENT
        due = timezone.now() + timedelta(days=website.content_for(hotel).transfer_days)
    elif method != "at_hotel":
        status = Status.AWAITING_PAYMENT
        due = timezone.now() + billing.CHECKOUT_WINDOW

    # Lock before letting go of the hold, so nobody can take the rooms in between.
    availability.lock_categories([r["category"] for r in rooms])
    availability.release_hold(hold, Hold.Status.CONVERTED)
    return services.create(
        hotel.id,
        {
            "rooms": rooms,
            "promo_code": quote.request.get("promo_code", ""),
            "expected_total": quote.total,
            "guest": {**data["guest"], "preferred_locale": data["locale"]},
            "locale": data["locale"],
            "source": Reservation.Source.WEBSITE,
            "status": status,
            "payment_due_at": due,
            "payment_method": method,
            "terms_accepted_at": timezone.now(),
            "special_requests": data.get("special_requests", ""),
        },
        None,
    )


def cancellable(reservation: Reservation) -> bool:
    first = min(line.check_in for line in reservation.rooms.all())
    return reservation.status in CHANGEABLE and first >= availability.business_date(
        reservation.hotel
    )


@transaction.atomic
def cancel(reservation: Reservation, expected_penalty: Decimal) -> Reservation:
    """The guest confirms the penalty they were shown; if it moved on, they are shown it again."""
    locked = Reservation.objects.select_for_update().get(pk=reservation.pk)
    if not cancellable(locked):
        raise DomainError("invalid_status", "This booking cannot be cancelled.", status=409)
    if services.penalty_for(locked) != expected_penalty:
        raise DomainError("price_changed", "The cancellation fee changed.", status=409)
    return services.cancel(locked.hotel_id, locked.pk, None, reason="guest")
