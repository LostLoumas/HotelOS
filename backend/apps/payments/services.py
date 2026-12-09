"""The bill (folio): what is owed, what was paid and what went back. One currency per folio."""

import json
import logging
import secrets
from datetime import date, timedelta
from decimal import Decimal

from django.db import transaction
from django.db.models import Sum
from django.utils import timezone

from apps.audit import services as audit
from apps.core import outbox
from apps.core.errors import DomainError
from apps.core.money import Money

from . import providers
from .models import (
    OFFLINE_METHODS,
    OPEN,
    RECEIVED,
    Folio,
    FolioCharge,
    Method,
    Payment,
    PaymentSettings,
    ProviderAccount,
    Refund,
    WebhookEvent,
)

logger = logging.getLogger(__name__)
ZERO = Decimal("0.00")
LINE_TYPES = {
    "room": "room",
    "extra_guest": "room",
    "service": "service",
    "tourist_tax": "tourist_tax",
}
# A payment only moves forward. Money can still arrive after we gave up on it.
MOVES = {
    "pending": {"processing", "paid", "failed", "expired"},
    "processing": {"paid", "failed", "expired"},
    "failed": {"paid"},
    "expired": {"paid"},
}
COUNTED_REFUNDS = (Refund.Status.REQUESTED, Refund.Status.PROCESSING, Refund.Status.SUCCEEDED)
STALE_AFTER = timedelta(minutes=5)
# Providers forget an idempotency key after a day: later repeats could act twice.
RESEND_WITHIN = timedelta(hours=23)


# ---- charges --------------------------------------------------------------------------------


def folio_for(hotel_id, reservation, currency: str) -> Folio:
    folio, _ = Folio.objects.get_or_create(
        reservation=reservation, currency=currency, defaults={"hotel_id": hotel_id}
    )
    return folio


def post_lines(folio: Folio, source_id, lines: list[dict], actor=None) -> None:
    FolioCharge.objects.bulk_create(
        FolioCharge(
            hotel_id=folio.hotel_id,
            folio=folio,
            currency=folio.currency,
            type=LINE_TYPES[line["type"]],
            source_id=source_id,
            description=line.get("name") or {},
            service_date=line["date"],
            quantity=line["quantity"],
            unit_price=line["unit_price"],
            net=line["net"],
            tax=line["tax"],
            gross=line["gross"],
            tax_rate_id=line["tax_rate_id"],
            posted_by=actor,
        )
        for line in lines
    )


def post_penalty(folio: Folio, source_id, amount: Decimal, day: date, actor=None) -> None:
    # No tax is applied: the fiscal treatment of penalties is for the accountant to confirm.
    FolioCharge.objects.create(
        hotel_id=folio.hotel_id,
        folio=folio,
        currency=folio.currency,
        type=FolioCharge.Type.PENALTY,
        source_id=source_id,
        service_date=day,
        quantity=1,
        unit_price=amount,
        net=amount,
        tax=0,
        gross=amount,
        posted_by=actor,
    )


def _reversal(charge: FolioCharge, actor) -> FolioCharge:
    return FolioCharge(
        hotel_id=charge.hotel_id,
        folio_id=charge.folio_id,
        currency=charge.currency,
        type=charge.type,
        source_id=charge.source_id,
        description=charge.description,
        service_date=charge.service_date,
        quantity=-charge.quantity,
        unit_price=charge.unit_price,
        net=-charge.net,
        tax=-charge.tax,
        gross=-charge.gross,
        tax_rate_id=charge.tax_rate_id,
        reverses=charge,
        posted_by=actor,
    )


def reverse_charges(folio: Folio, source_id, actor=None) -> None:
    open_charges = FolioCharge.objects.select_for_update(of=("self",)).filter(
        folio=folio, source_id=source_id, reverses__isnull=True, reversal__isnull=True
    )
    FolioCharge.objects.bulk_create(_reversal(c, actor) for c in list(open_charges))


@transaction.atomic
def reverse_charge(hotel_id, charge_id, reason: str, actor) -> FolioCharge:
    charge = FolioCharge.objects.filter(pk=charge_id, hotel_id=hotel_id).first()
    if not charge:
        raise DomainError("not_found", "Charge not found.", status=404)
    Folio.objects.select_for_update().get(pk=charge.folio_id)
    if charge.reverses_id or FolioCharge.objects.filter(reverses=charge).exists():
        raise DomainError("already_reversed", "This charge is already reversed.", status=409)
    reversal = _reversal(charge, actor)
    reversal.save()
    audit.record(
        "charge.reversed",
        actor=actor,
        hotel_id=hotel_id,
        obj=charge,
        changes={"amount": str(charge.gross), "currency": charge.currency, "reason": reason},
    )
    return reversal


# ---- totals ---------------------------------------------------------------------------------


def _total(queryset, field="amount") -> Decimal:
    return queryset.aggregate(total=Sum(field))["total"] or ZERO


def charged(folio: Folio) -> Decimal:
    return _total(folio.charges, "gross")


def received(folio: Folio) -> Decimal:
    return _total(folio.payments.filter(status__in=RECEIVED))


def refunded(folio: Folio) -> Decimal:
    return _total(Refund.objects.filter(payment__folio=folio, status=Refund.Status.SUCCEEDED))


def committed(folio: Folio) -> Decimal:
    """Money received and kept, plus money that is on its way."""
    on_way = folio.payments.filter(status__in=OPEN).exclude(
        status=Payment.Status.PENDING, provider_account__isnull=False
    )
    return received(folio) - refunded(folio) + _total(on_way)


def balance(folio: Folio) -> Decimal:
    return charged(folio) - received(folio) + refunded(folio)


def payment_status(folio: Folio) -> str:
    paid, back = received(folio), refunded(folio)
    if back:
        return "refunded" if back >= paid else "partially_refunded"
    if paid:
        due = charged(folio)
        return "paid" if due > 0 and paid >= due else "partially_paid"
    statuses = [p.status for p in folio.payments.all()]  # newest first
    if "processing" in statuses:
        return "processing"
    return "failed" if statuses and statuses[0] == "failed" else "pending"


# ---- taking money ---------------------------------------------------------------------------


def online_methods(hotel, currency: str) -> dict[str, ProviderAccount]:
    """Method -> the account that takes it."""
    classes = providers.available(hotel.country_code)
    methods = {}
    for account in ProviderAccount.objects.filter(hotel=hotel, is_active=True):
        provider = classes.get(account.provider)
        if provider and currency in provider.currencies:
            methods.update({m: account for m in account.method_types if m in provider.methods})
    return methods


def supersede(folio: Folio) -> None:
    """A payer starting again: close online attempts they never finished."""
    for payment in folio.payments.filter(
        status=Payment.Status.PENDING, provider_account__isnull=False
    ).select_related("provider_account__hotel"):
        try:
            if not payment.provider_ref:
                apply_status(payment.id, providers.base.ProviderStatus("failed"), announce=False)
                continue
            adapter = providers.adapter(payment.provider_account)
            if adapter.cancel(payment.provider_ref):
                apply_status(payment.id, providers.base.ProviderStatus("expired"), announce=False)
            else:
                refresh(payment)
        except providers.ProviderError as error:
            logger.warning("Could not close payment %s: %s", payment.id, error)


def take(
    folio: Folio,
    *,
    amount: Decimal,
    limit: Decimal,
    method: str,
    purpose: str,
    key: str,
    actor=None,
    reference: str = "",
    intent: dict | None = None,
) -> Payment:
    """Record or start one payment. `limit` is what the folio may receive in total."""
    if not key:
        raise DomainError("idempotency_key_required", "Send an Idempotency-Key header.")
    key = f"{folio.id}:{key}"[:200]
    existing = Payment.objects.filter(idempotency_key=key).first()
    if existing:
        if existing.method != method or existing.amount != amount:
            raise DomainError("idempotency_key_reused", "Key used for another request.", 422)
        return _start(existing, intent)

    account = None
    if method not in OFFLINE_METHODS:
        account = online_methods(folio.reservation.hotel, folio.currency).get(method)
        if not account:
            raise DomainError("payment_method", "Choose another way to pay.", status=409)
        supersede(folio)

    with transaction.atomic():
        Folio.objects.select_for_update().get(pk=folio.pk)
        outstanding = limit - committed(folio)
        if amount <= 0 or amount > outstanding:
            raise DomainError(
                "amount_exceeds_due", f"At most {max(outstanding, ZERO)} is due.", status=409
            )
        # Cash and card-terminal money is in hand when staff record it. A transfer is not.
        settled = method in (Method.CASH, Method.TPA)
        payment = Payment.objects.create(
            hotel_id=folio.hotel_id,
            folio=folio,
            currency=folio.currency,
            amount=amount,
            method=method,
            provider_account=account,
            purpose=purpose,
            status=Payment.Status.PAID if settled else Payment.Status.PENDING,
            paid_at=timezone.now() if settled else None,
            reference=reference,
            idempotency_key=key,
            recorded_by=actor,
        )
        audit.record(
            "payment.created",
            actor=actor,
            hotel_id=folio.hotel_id,
            obj=payment,
            changes={"amount": str(amount), "currency": folio.currency, "method": method},
        )
        if settled:
            outbox.publish("payment.succeeded", {"payment_id": str(payment.id)})
    return _start(payment, intent)


def _start(payment: Payment, intent: dict | None) -> Payment:
    """Ask the provider to open the payment. Safe to repeat: the provider dedupes on our id."""
    if not payment.provider_account or payment.provider_ref or payment.status != "pending":
        return payment
    urls = {k: intent[k].format(payment=payment.id) for k in ("return_url", "cancel_url")}
    request = providers.Intent(
        payment_id=str(payment.id),
        amount=Money(payment.amount, payment.currency),
        method=payment.method,
        **{**intent, **urls},
    )
    try:
        action = providers.adapter(payment.provider_account).create_payment(request)
    except providers.ProviderError as error:
        logger.error("Payment %s could not start: %s", payment.id, error)
        apply_status(payment.id, providers.base.ProviderStatus("failed"), announce=False)
        raise DomainError(
            "payment_unavailable", "The payment service did not answer.", status=502
        ) from None
    payment.provider_ref = action.provider_ref
    payment.instructions = {"type": action.type, **action.data}
    payment.save(update_fields=["provider_ref", "instructions", "updated_at"])
    return payment


@transaction.atomic
def apply_status(payment_id, result, *, announce=True) -> Payment:
    payment = Payment.objects.select_for_update().get(pk=payment_id)
    new = result.status
    if new not in MOVES.get(payment.status, ()):
        return payment
    if new == "paid" and result.amount and result.amount != Money(payment.amount, payment.currency):
        payment.attention = "amount_mismatch"
        payment.save(update_fields=["attention", "updated_at"])
        audit.record(
            "payment.amount_mismatch",
            hotel_id=payment.hotel_id,
            obj=payment,
            changes={"reported": result.amount.as_dict()},
        )
        return payment
    before, payment.status = payment.status, new
    if new == "paid":
        payment.paid_at = timezone.now()
    payment.save(update_fields=["status", "paid_at", "updated_at"])
    audit.record(f"payment.{new}", hotel_id=payment.hotel_id, obj=payment, changes={"from": before})
    topic = {"paid": "payment.succeeded", "failed": "payment.failed", "expired": "payment.expired"}
    if announce and new in topic:
        outbox.publish(topic[new], {"payment_id": str(payment.id)})
    return payment


def refresh(payment: Payment) -> Payment:
    """Ask the provider where a payment stands. Its answer, not a callback, decides."""
    if not (payment.provider_account and payment.provider_ref):
        return payment
    result = providers.adapter(payment.provider_account).fetch_status(payment.provider_ref)
    return apply_status(payment.id, result)


def _locked_payment(hotel_id, pk) -> Payment:
    payment = Payment.objects.select_for_update().filter(pk=pk, hotel_id=hotel_id).first()
    if not payment:
        raise DomainError("not_found", "Payment not found.", status=404)
    return payment


@transaction.atomic
def confirm_offline(hotel_id, pk, actor, *, received_money: bool, reference="") -> Payment:
    payment = _locked_payment(hotel_id, pk)
    if payment.provider_account_id or payment.status != Payment.Status.PENDING:
        raise DomainError("invalid_status", "This payment is not waiting for you.", status=409)
    payment.reference = reference or payment.reference
    payment.save(update_fields=["reference", "updated_at"])
    audit.record(
        "payment.confirmed_offline" if received_money else "payment.not_received",
        actor=actor,
        hotel_id=hotel_id,
        obj=payment,
        changes={"amount": str(payment.amount), "currency": payment.currency},
    )
    return apply_status(
        payment.id,
        providers.base.ProviderStatus("paid" if received_money else "failed"),
        announce=received_money,
    )


@transaction.atomic
def resolve_attention(hotel_id, pk, note: str, actor) -> Payment:
    payment = _locked_payment(hotel_id, pk)
    audit.record(
        "payment.attention_resolved",
        actor=actor,
        hotel_id=hotel_id,
        obj=payment,
        changes={"was": payment.attention, "note": note},
    )
    payment.attention = ""
    payment.save(update_fields=["attention", "updated_at"])
    return payment


def flag(payment: Payment, reason: str) -> None:
    Payment.objects.filter(pk=payment.pk).update(attention=reason, updated_at=timezone.now())
    audit.record(f"payment.{reason}", hotel_id=payment.hotel_id, obj=payment)


# ---- refunds --------------------------------------------------------------------------------


def settings_for(hotel_id) -> PaymentSettings:
    return PaymentSettings.objects.get_or_create(hotel_id=hotel_id)[0]


def request_refund(hotel_id, payment_id, *, amount, reason, key, actor, reference="") -> Refund:
    if not key:
        raise DomainError("idempotency_key_required", "Send an Idempotency-Key header.")
    key = f"{payment_id}:{key}"[:200]
    with transaction.atomic():
        payment = _locked_payment(hotel_id, payment_id)
        existing = Refund.objects.filter(idempotency_key=key).first()
        if existing:
            if existing.amount != amount:
                raise DomainError("idempotency_key_reused", "Key used for another request.", 422)
            return existing
        if payment.status not in (Payment.Status.PAID, Payment.Status.PARTIALLY_REFUNDED):
            raise DomainError("invalid_status", "Nothing to refund on this payment.", status=409)
        previous = _total(payment.refunds.filter(status__in=COUNTED_REFUNDS))
        if amount <= 0 or amount > payment.amount - previous:
            raise DomainError(
                "amount_exceeds_paid",
                f"At most {payment.amount - previous} can be refunded.",
                status=409,
            )
        if not payment.provider_account_id and not reference:
            raise DomainError("reference_required", "Record how the money was returned.")
        limit = settings_for(hotel_id).refund_approval_above.get(payment.currency)
        # Counted together, so a large refund cannot be split to avoid the second person.
        needs_approval = limit is not None and previous + amount > Decimal(limit)
        refund = Refund.objects.create(
            hotel_id=hotel_id,
            payment=payment,
            currency=payment.currency,
            amount=amount,
            status=Refund.Status.REQUESTED if needs_approval else Refund.Status.PROCESSING,
            reason=reason,
            reference=reference,
            idempotency_key=key,
            requested_by=actor,
        )
        audit.record(
            "refund.requested",
            actor=actor,
            hotel_id=hotel_id,
            obj=refund,
            changes={"amount": str(amount), "currency": payment.currency, "reason": reason},
        )
    return refund if needs_approval else send_refund(refund.id)


def decide_refund(hotel_id, refund_id, actor, *, approve: bool) -> Refund:
    with transaction.atomic():
        refund = Refund.objects.select_for_update().filter(pk=refund_id, hotel_id=hotel_id).first()
        if not refund:
            raise DomainError("not_found", "Refund not found.", status=404)
        if refund.status != Refund.Status.REQUESTED:
            raise DomainError("invalid_status", "This refund is already decided.", status=409)
        if approve and refund.requested_by_id == actor.id:
            raise DomainError("second_person_required", "Someone else must approve.", status=403)
        refund.status = Refund.Status.PROCESSING if approve else Refund.Status.REJECTED
        refund.approved_by = actor
        refund.save(update_fields=["status", "approved_by", "updated_at"])
        audit.record(
            "refund.approved" if approve else "refund.rejected",
            actor=actor,
            hotel_id=hotel_id,
            obj=refund,
        )
    return send_refund(refund.id) if approve else refund


def send_refund(refund_id) -> Refund:
    refund = Refund.objects.select_related("payment__provider_account__hotel").get(pk=refund_id)
    payment = refund.payment
    if refund.status != Refund.Status.PROCESSING or refund.provider_ref:
        return refund
    if not payment.provider_account:
        return finish_refund(refund.id, "succeeded")
    try:
        result = providers.adapter(payment.provider_account).refund(
            payment.provider_ref, Money(refund.amount, refund.currency), str(refund.id)
        )
    except providers.ProviderError as error:
        logger.error("Refund %s: %s", refund.id, error)
        if error.definitive:
            return finish_refund(refund.id, "failed")
        flag(payment, "refund_unconfirmed")
        return refund
    refund.provider_ref = result.provider_ref
    refund.save(update_fields=["provider_ref", "updated_at"])
    return finish_refund(refund.id, result.status)


@transaction.atomic
def finish_refund(refund_id, status: str) -> Refund:
    payment_id = Refund.objects.values_list("payment_id", flat=True).get(pk=refund_id)
    payment = Payment.objects.select_for_update().get(pk=payment_id)
    refund = Refund.objects.select_for_update().get(pk=refund_id)
    # A provider can take back a success (the bank bounces it): the money is then still ours.
    allowed = {"processing": ("succeeded", "failed"), "succeeded": ("failed",)}
    if status not in allowed.get(refund.status, ()):
        return refund
    refund.status = status
    refund.completed_at = timezone.now()
    refund.save(update_fields=["status", "completed_at", "updated_at"])
    back = _total(payment.refunds.filter(status=Refund.Status.SUCCEEDED))
    if not back:
        payment.status = Payment.Status.PAID
    elif back >= payment.amount:
        payment.status = Payment.Status.REFUNDED
    else:
        payment.status = Payment.Status.PARTIALLY_REFUNDED
    if status == "failed":
        payment.attention = "refund_failed"
    payment.save(update_fields=["status", "attention", "updated_at"])
    audit.record(f"refund.{status}", hotel_id=refund.hotel_id, obj=refund)
    return refund


# ---- callbacks and housekeeping -------------------------------------------------------------


def receive_webhook(provider: str, account_id, headers, body: bytes) -> None:
    account = (
        ProviderAccount.objects.select_related("hotel")
        .filter(pk=account_id, provider=provider)
        .first()
    )
    if not account:
        raise DomainError("not_found", "Unknown account.", status=404)
    try:
        event = providers.adapter(account).verify_webhook(headers, body)
    except (providers.ProviderError, KeyError, ValueError) as error:
        logger.warning("Rejected payment callback for account %s: %s", account.id, error)
        raise DomainError("bad_signature", "The signature is not valid.") from None
    with transaction.atomic():
        record, created = WebhookEvent.objects.get_or_create(
            provider_account=account,
            external_id=event.external_id,
            defaults={
                "hotel_id": account.hotel_id,
                "kind": event.kind,
                "object_ref": event.object_ref,
                "event_type": event.event_type,
            },
        )
        if created and event.kind != "other":
            outbox.publish("payment.webhook", {"event_id": str(record.id)})


@outbox.handler("payment.close")
def _close_unfinished(payload: dict) -> None:
    folio = Folio.objects.filter(pk=payload["folio_id"]).first()
    if folio:
        supersede(folio)


@outbox.handler("payment.webhook")
def _process_webhook(payload: dict) -> None:
    event = WebhookEvent.objects.select_related("provider_account__hotel").get(
        pk=payload["event_id"]
    )
    account = event.provider_account
    if event.kind == "payment":
        # Raises if we do not know it yet, so that delivery is tried again.
        refresh(account.payments.get(provider_ref=event.object_ref))
    elif event.kind == "refund":
        refund = Refund.objects.filter(
            payment__provider_account=account, provider_ref=event.object_ref
        ).first()
        if refund:
            result = providers.adapter(account).fetch_refund(refund.provider_ref)
            finish_refund(refund.id, result.status)
    event.processed_at = timezone.now()
    event.save(update_fields=["processed_at", "updated_at"])


def check_open() -> int:
    """Ask about payments and refunds whose callback never came."""
    now = timezone.now()
    checked = 0
    stuck = Payment.objects.filter(
        status__in=OPEN, provider_account__isnull=False, updated_at__lt=now - STALE_AFTER
    ).exclude(provider_ref="")
    for payment in stuck.select_related("provider_account__hotel")[:200]:
        try:
            refresh(payment)
            checked += 1
        except providers.ProviderError as error:
            logger.warning("Could not check payment %s: %s", payment.id, error)
    waiting = Refund.objects.filter(
        status=Refund.Status.PROCESSING, updated_at__lt=now - STALE_AFTER
    ).select_related("payment__provider_account__hotel")
    for refund in waiting[:200]:
        try:
            if refund.provider_ref:
                adapter = providers.adapter(refund.payment.provider_account)
                finish_refund(refund.id, adapter.fetch_refund(refund.provider_ref).status)
            elif refund.created_at > now - RESEND_WITHIN:
                send_refund(refund.id)
            else:
                flag(refund.payment, "refund_unconfirmed")
            checked += 1
        except providers.ProviderError as error:
            logger.warning("Could not check refund %s: %s", refund.id, error)
    return checked


# ---- provider accounts ----------------------------------------------------------------------


@transaction.atomic
def save_account(hotel, provider: str, data: dict, actor) -> ProviderAccount:
    classes = providers.available(hotel.country_code)
    if provider not in classes:
        raise DomainError("provider_unavailable", "Not available for this country.", status=409)
    cls = classes[provider]
    account = (
        ProviderAccount.objects.select_for_update().filter(hotel=hotel, provider=provider).first()
    ) or ProviderAccount(hotel=hotel, provider=provider, method_types=[])
    account.mode = data.get("mode", account.mode)
    account.method_types = sorted(set(data.get("method_types", account.method_types)))
    account.is_active = data.get("is_active", account.is_active)
    if set(account.method_types) - cls.methods:
        raise DomainError("payment_method", "The provider does not offer that method.")
    credentials = json.loads(account.credentials or "{}")
    # Write-only: only the fields sent are replaced.
    credentials.update({k: v for k, v in data.get("credentials", {}).items() if v})
    if provider == "fake":
        credentials.setdefault("webhook_secret", secrets.token_urlsafe(32))
    account.credentials = json.dumps(credentials)
    if account.is_active:
        if not account.method_types or not cls(account, credentials).check_credentials(
            account.mode
        ):
            raise DomainError("credentials_invalid", "Check the keys and that they match the mode.")
        others = ProviderAccount.objects.filter(
            hotel=hotel, is_active=True, method_types__overlap=account.method_types
        ).exclude(pk=account.pk)
        if others.exists():
            raise DomainError("method_taken", "Another provider takes that method.", status=409)
    account.save()
    audit.record(
        "payment_provider.saved",
        actor=actor,
        hotel_id=hotel.id,
        obj=account,
        changes={
            "mode": account.mode,
            "methods": account.method_types,
            "active": account.is_active,
            "keys_replaced": sorted(data.get("credentials", {})),
        },
    )
    return account
