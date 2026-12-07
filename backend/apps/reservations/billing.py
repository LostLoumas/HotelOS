"""What a booking costs, how it gets paid, and what a payment does to it.

Payments knows bills, not bookings: it announces results and this module reacts.
"""

import logging
from datetime import timedelta
from decimal import Decimal

from django.conf import settings
from django.db import transaction
from django.utils import timezone

from apps.audit import services as audit
from apps.availability import services as availability
from apps.availability.models import RoomAllocation
from apps.core import outbox
from apps.core.errors import DomainError
from apps.payments import services as folios
from apps.payments.models import OPEN, Folio, Payment
from apps.pricing import engine
from apps.services.models import Service

from . import services
from .models import UNCONFIRMED, Reservation, Status

logger = logging.getLogger(__name__)
ZERO = Decimal("0.00")
# Time to finish an online payment before the rooms are let go.
CHECKOUT_WINDOW = timedelta(minutes=60)
CHECKOUT_LIMIT = timedelta(hours=2)  # however often the payer starts again
# A Multibanco voucher stays payable for 7 days.
VOUCHER_DAYS = 8
VOUCHER_LIMIT = timedelta(days=9)


def folio_of(reservation: Reservation) -> Folio:
    return folios.folio_for(reservation.hotel_id, reservation, reservation.currency)


def _prices(reservation) -> list[dict]:
    return [line.snapshots.last().data for line in reservation.rooms.all()]


def quoted_total(reservation) -> Decimal:
    return sum((Decimal(p["total"]) for p in _prices(reservation)), ZERO)


def deposit(reservation) -> Decimal:
    return sum(
        (Decimal(p["deposit"]["amount"]) for p in _prices(reservation) if p["deposit"]), ZERO
    )


def expected(reservation, folio: Folio) -> Decimal:
    """What this booking may be paid in total. Until confirmed, nothing is on the bill yet."""
    unbilled = reservation.status in UNCONFIRMED or (
        reservation.cancel_reason == "expired" and not folio.charges.exists()
    )
    return quoted_total(reservation) if unbilled else folios.charged(folio)


def needed_to_confirm(reservation) -> Decimal:
    return deposit(reservation) or quoted_total(reservation)


def due_now(reservation, folio: Folio) -> Decimal:
    if reservation.status == Status.AWAITING_PAYMENT:
        wanted = needed_to_confirm(reservation)
    elif reservation.status in (Status.CONFIRMED, Status.CHECKED_IN):
        wanted = expected(reservation, folio)
    else:
        return ZERO
    return max(ZERO, wanted - folios.committed(folio))


def _purpose(reservation, amount: Decimal, total: Decimal) -> str:
    if amount >= total:
        return Payment.Purpose.FULL
    if reservation.status in UNCONFIRMED:
        return Payment.Purpose.DEPOSIT
    return Payment.Purpose.BALANCE


def _intent(reservation, locale: str) -> dict:
    page = f"{settings.FRONTEND_URL}/{locale}/booking/paid?payment={{payment}}"
    return {
        "description": f"{reservation.hotel.name} · {reservation.reference}",
        "locale": locale,
        "email": reservation.guest.email,
        # No booking token in these: the provider would see it.
        "return_url": page,
        "cancel_url": page + "&cancelled=1",
    }


def take_payment(hotel_id, folio_id, data: dict, key: str, actor) -> Payment:
    """Staff record cash, a terminal payment or a transfer, or start an online one."""
    folio = (
        Folio.objects.select_related("reservation__hotel", "reservation__guest")
        .filter(pk=folio_id, hotel_id=hotel_id)
        .first()
    )
    if not folio:
        raise DomainError("not_found", "Bill not found.", status=404)
    reservation = folio.reservation
    total = expected(reservation, folio)
    return folios.take(
        folio,
        amount=data["amount"],
        limit=total,
        method=data["method"],
        purpose=_purpose(reservation, data["amount"], total),
        key=key,
        actor=actor,
        reference=data.get("reference", ""),
        intent=_intent(reservation, reservation.locale),
    )


def _extend_deadline(reservation_id, method: str) -> None:
    with transaction.atomic():
        reservation = Reservation.objects.select_for_update().get(pk=reservation_id)
        if reservation.status != Status.AWAITING_PAYMENT:
            return
        window, limit = CHECKOUT_WINDOW, CHECKOUT_LIMIT
        if method == "multibanco":
            window, limit = timedelta(days=VOUCHER_DAYS), VOUCHER_LIMIT
        due = min(timezone.now() + window, reservation.created_at + limit)
        reservation.payment_method = method
        if reservation.payment_due_at and due > reservation.payment_due_at:
            reservation.payment_due_at = due
            RoomAllocation.objects.filter(
                reservation_room__reservation=reservation, released_at__isnull=True
            ).update(expires_at=due, updated_at=timezone.now())
        reservation.save(update_fields=["payment_method", "payment_due_at", "updated_at"])


def pay_online(reservation: Reservation, method: str, key: str, locale: str) -> Payment:
    """The guest pays what is due now. The amount is ours to decide, never theirs."""
    hotel = reservation.hotel
    folio = folio_of(reservation)
    if method not in folios.online_methods(hotel, reservation.currency):
        raise DomainError("payment_method", "Choose another way to pay.", status=409)
    previous = Payment.objects.filter(idempotency_key=f"{folio.id}:{key}"[:200]).first()
    if previous:
        amount = previous.amount
    else:
        if method == "multibanco":
            first = min(line.check_in for line in reservation.rooms.all())
            if (first - availability.business_date(hotel)).days <= VOUCHER_DAYS:
                raise DomainError("payment_method", "Choose another way to pay.", status=409)
        amount = due_now(reservation, folio)
        if amount <= 0:
            if folio.payments.filter(status__in=OPEN).exists():
                raise DomainError("payment_in_progress", "A payment is already on its way.", 409)
            raise DomainError("nothing_due", "There is nothing to pay.", status=409)
    total = expected(reservation, folio)
    payment = folios.take(
        folio,
        amount=amount,
        limit=total,
        method=method,
        purpose=_purpose(reservation, amount, total),
        key=key,
        intent=_intent(reservation, locale),
    )
    _extend_deadline(reservation.id, method)
    return payment


@transaction.atomic
def add_charge(hotel_id, folio_id, service_id, quantity: int, actor):
    """An extra consumed during the stay, at today's price and tax rate."""
    folio = Folio.objects.select_for_update().filter(pk=folio_id, hotel_id=hotel_id).first()
    if not folio:
        raise DomainError("not_found", "Bill not found.", status=404)
    reservation = folio.reservation
    # After departure too: a minibar bill can surface late.
    if reservation.status not in (Status.CONFIRMED, Status.CHECKED_IN, Status.CHECKED_OUT):
        raise DomainError("invalid_status", "Confirm the booking first.", status=409)
    hotel = reservation.hotel
    service = Service.objects.filter(pk=service_id, hotel_id=hotel_id, is_active=True).first()
    if not service:
        raise DomainError("service_unavailable", "That service is not available.", status=409)
    if service.currency != folio.currency:
        raise DomainError("currency_mismatch", "Service priced in another currency.", status=409)
    line = engine.extra_line(hotel, service, quantity, availability.business_date(hotel))
    folios.post_lines(folio, None, [line], actor)
    audit.record(
        "charge.posted",
        actor=actor,
        hotel_id=hotel_id,
        obj=folio,
        changes={"service": service.code, "quantity": quantity, "gross": line["gross"]},
    )
    return folio


# ---- reacting to payments -------------------------------------------------------------------


@outbox.handler("payment.succeeded")
def _payment_succeeded(payload: dict) -> None:
    payment = Payment.objects.select_related("folio").get(pk=payload["payment_id"])
    reservation = Reservation.objects.select_for_update().get(pk=payment.folio.reservation_id)
    folio = payment.folio
    kept = folios.received(folio) - folios.refunded(folio)
    enough = kept >= needed_to_confirm(reservation)

    if reservation.status in UNCONFIRMED and enough:
        try:
            services.confirm(reservation.hotel_id, reservation.id, None)
        except DomainError as error:
            if error.code != "no_availability":
                raise
            services.cancel(reservation.hotel_id, reservation.id, None, reason="expired")
            _revive(reservation, payment)
    elif reservation.status == Status.CANCELLED:
        if reservation.cancel_reason == "expired" and enough:
            _revive(reservation, payment)
        elif kept > folios.charged(folio):
            folios.flag(payment, "paid_after_cancel")
    outbox.publish("payment.email", {"payment_id": str(payment.id), "kind": "received"})


def _revive(reservation, payment) -> None:
    try:
        services.reinstate(reservation.hotel_id, reservation.id)
    except DomainError as error:
        # Never silently confirmed: a person rebooks or refunds.
        logger.warning("Late payment %s: %s", payment.id, error.code)
        folios.flag(payment, "late_payment_no_room")


def _tell_guest_it_failed(payload: dict) -> None:
    payment = Payment.objects.get(pk=payload["payment_id"])
    if payment.provider_account_id and not payment.recorded_by_id:
        outbox.publish("payment.email", {"payment_id": str(payment.id), "kind": "failed"})


outbox.handler("payment.failed")(_tell_guest_it_failed)
outbox.handler("payment.expired")(_tell_guest_it_failed)
