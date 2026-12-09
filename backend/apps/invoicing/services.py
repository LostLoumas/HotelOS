import hashlib
import json
import logging
from decimal import Decimal

from django.db import transaction
from django.utils import timezone

from apps.audit import services as audit
from apps.core import outbox
from apps.core.errors import DomainError
from apps.payments.models import Folio, FolioCharge
from apps.taxation.models import TaxRate
from apps.website import services as website

from . import providers
from .models import (
    HOLDING,
    FiscalDocument,
    FiscalDocumentLine,
    FiscalProviderConfig,
    FiscalSubmission,
)

logger = logging.getLogger(__name__)
ZERO = Decimal("0.00")
Status = FiscalDocument.Status
CHARGE_NAMES = {
    "pt": {
        "room": "Alojamento",
        "service": "Serviço",
        "tourist_tax": "Taxa turística",
        "penalty": "Taxa de cancelamento",
        "adjustment": "Ajuste",
    },
    "en": {
        "room": "Accommodation",
        "service": "Service",
        "tourist_tax": "Tourist tax",
        "penalty": "Cancellation fee",
        "adjustment": "Adjustment",
    },
}


def config_for(hotel_id) -> FiscalProviderConfig | None:
    config = FiscalProviderConfig.objects.filter(hotel_id=hotel_id).first()
    return config if config and config.adapter in providers.available() else None


@website.register_check("fiscal")
def _has_invoicing(hotel) -> bool:
    return config_for(hotel.id) is not None


@transaction.atomic
def set_provider(hotel_id, adapter: str, software_name: str, actor) -> FiscalProviderConfig:
    if adapter not in providers.available():
        raise DomainError("provider_unavailable", "That option is not available.", status=409)
    config, _ = FiscalProviderConfig.objects.update_or_create(
        hotel_id=hotel_id, defaults={"adapter": adapter, "software_name": software_name}
    )
    audit.record(
        "fiscal_provider.saved",
        actor=actor,
        hotel_id=hotel_id,
        obj=config,
        changes={"adapter": adapter, "software": software_name},
    )
    return config


def nif_is_valid(nif: str) -> bool:
    """Portuguese tax number check digit."""
    if len(nif) != 9 or not nif.isdigit():
        return False
    total = sum(int(digit) * weight for digit, weight in zip(nif, range(9, 1, -1), strict=False))
    check = 11 - total % 11
    return int(nif[8]) == (0 if check >= 10 else check)


def uninvoiced(folio: Folio) -> list[FolioCharge]:
    """Charges on no live document. A charge reversed before it was ever invoiced is dropped."""
    held = set(
        FiscalDocumentLine.objects.filter(
            document__folio=folio, document__type="invoice", document__status__in=HOLDING
        ).values_list("folio_charge_id", flat=True)
    )
    free = [c for c in folio.charges.all() if c.id not in held]
    ids = {c.id for c in free}
    cancelled = {c.reverses_id for c in free if c.reverses_id in ids}
    return [c for c in free if c.id not in cancelled and c.reverses_id not in cancelled]


def _line(charge: FolioCharge, language: str, rates: dict) -> dict:
    rate = rates.get(charge.tax_rate_id)
    name = charge.description.get("en" if language == "en" else "pt-PT")
    label = name or CHARGE_NAMES[language][charge.type]
    return {
        "folio_charge": charge,
        "description": f"{label} · {charge.service_date.isoformat()}"[:200],
        "quantity": charge.quantity,
        "unit_price": charge.unit_price,
        "net": charge.net,
        "tax": charge.tax,
        "gross": charge.gross,
        "tax_code": rate.tax_code if rate else "",
        "tax_rate": rate.rate if rate else ZERO,
        "exemption_reason": rate.exemption_reason if rate else "",
    }


def _create(folio, kind, lines, customer, key, actor, config, **extra) -> FiscalDocument:
    automatic = providers.available()[config.adapter].automatic
    document = FiscalDocument.objects.create(
        hotel_id=folio.hotel_id,
        folio=folio,
        type=kind,
        status=Status.SUBMITTING if automatic else Status.DRAFT,
        adapter=config.adapter,
        customer=customer,
        currency=folio.currency,
        net=sum((line["net"] for line in lines), ZERO),
        tax=sum((line["tax"] for line in lines), ZERO),
        gross=sum((line["gross"] for line in lines), ZERO),
        idempotency_key=key,
        created_by=actor,
        **extra,
    )
    FiscalDocumentLine.objects.bulk_create(
        FiscalDocumentLine(hotel_id=folio.hotel_id, document=document, **line) for line in lines
    )
    audit.record(
        "fiscal.requested",
        actor=actor,
        hotel_id=folio.hotel_id,
        obj=document,
        changes={"type": kind, "gross": str(document.gross), "currency": folio.currency},
    )
    if automatic:
        outbox.publish("fiscal.issue", {"document_id": str(document.id)})
    return document


def _require_config(hotel_id) -> FiscalProviderConfig:
    config = config_for(hotel_id)
    if not config:
        raise DomainError("fiscal_not_configured", "Set up invoicing first.", status=409)
    return config


@transaction.atomic
def issue(hotel_id, folio_id, customer: dict, key: str, actor) -> FiscalDocument:
    if not key:
        raise DomainError("idempotency_key_required", "Send an Idempotency-Key header.")
    folio = (
        Folio.objects.select_for_update(of=("self",))
        .select_related("reservation__guest", "reservation__hotel")
        .filter(pk=folio_id, hotel_id=hotel_id)
        .first()
    )
    if not folio:
        raise DomainError("not_found", "Bill not found.", status=404)
    key = f"{folio.id}:{key}"[:200]
    if existing := FiscalDocument.objects.filter(idempotency_key=key).first():
        return existing
    config = _require_config(hotel_id)
    charges = uninvoiced(folio)
    if not charges:
        raise DomainError("nothing_to_invoice", "Every charge is already invoiced.", status=409)
    if any(c.reverses_id for c in charges):
        raise DomainError(
            "credit_note_needed", "An invoiced charge was reversed: credit it first.", status=409
        )
    reservation = folio.reservation
    guest = reservation.guest
    customer = {
        "name": customer.get("name") or guest.full_name,
        "nif": (customer.get("nif") or guest.nif or "").replace(" ", ""),
        "address": customer.get("address", ""),
        "country": (customer.get("country") or guest.residence_country or "").upper(),
    }
    domestic = reservation.hotel.country_code == "PT" and customer["country"] in ("", "PT")
    if domestic and customer["nif"] and not nif_is_valid(customer["nif"]):
        raise DomainError("nif_invalid", "Check the tax number.")
    language = "en" if reservation.locale == "en" else "pt"
    rates = TaxRate.objects.in_bulk([c.tax_rate_id for c in charges if c.tax_rate_id])
    lines = [_line(c, language, rates) for c in charges]
    return _create(folio, FiscalDocument.Type.INVOICE, lines, customer, key, actor, config)


def _locked(hotel_id, pk) -> FiscalDocument:
    document = FiscalDocument.objects.select_for_update().filter(pk=pk, hotel_id=hotel_id).first()
    if not document:
        raise DomainError("not_found", "Document not found.", status=404)
    return document


@transaction.atomic
def credit_note(hotel_id, pk, reason: str, key: str, actor) -> FiscalDocument:
    """Correct an issued invoice by crediting all of it; its charges can then be invoiced again."""
    if not key:
        raise DomainError("idempotency_key_required", "Send an Idempotency-Key header.")
    original = _locked(hotel_id, pk)
    key = f"{original.id}:{key}"[:200]
    if existing := FiscalDocument.objects.filter(idempotency_key=key).first():
        return existing
    if (
        original.type != FiscalDocument.Type.INVOICE
        or original.status != Status.ISSUED
        or original.corrections.exclude(status=Status.DISCARDED).exists()
    ):
        raise DomainError("invalid_status", "This document cannot be credited.", status=409)
    config = _require_config(hotel_id)
    fields = [f for f in _line_fields() if f != "folio_charge"]
    lines = [
        {"folio_charge": line.folio_charge, **{f: getattr(line, f) for f in fields}}
        for line in original.lines.select_related("folio_charge")
    ]
    return _create(
        original.folio,
        FiscalDocument.Type.CREDIT_NOTE,
        lines,
        original.customer,
        key,
        actor,
        config,
        corrects=original,
        reason=reason,
    )


def _line_fields() -> list[str]:
    return [
        "folio_charge",
        "description",
        "quantity",
        "unit_price",
        "net",
        "tax",
        "gross",
        "tax_code",
        "tax_rate",
        "exemption_reason",
    ]


def _mark_issued(document: FiscalDocument, result: providers.Issued, actor=None) -> None:
    document.status = Status.ISSUED
    document.provider_number = result.number
    document.series = result.series
    document.atcud = result.atcud
    document.qr_payload = result.qr_payload
    document.certification_ref = result.certification_ref
    document.issued_at = timezone.now()
    document.error = ""
    document.save()
    if document.corrects_id:
        original = FiscalDocument.objects.select_for_update().get(pk=document.corrects_id)
        original.status = Status.CREDITED
        original.save(update_fields=["status", "updated_at"])
    audit.record(
        "fiscal.issued",
        actor=actor,
        hotel_id=document.hotel_id,
        obj=document,
        changes={"document": document.provider_number},
    )


@transaction.atomic
def record(hotel_id, pk, data: dict, actor) -> FiscalDocument:
    """Staff issued it in the certified software and now write down what it is."""
    document = _locked(hotel_id, pk)
    if document.adapter != "manual" or document.status != Status.DRAFT:
        raise DomainError("invalid_status", "Nothing to record here.", status=409)
    if FiscalDocument.objects.filter(
        hotel_id=hotel_id, provider_number=data["provider_number"]
    ).exists():
        raise DomainError("number_used", "That number is already recorded.", status=409)
    _mark_issued(
        document,
        providers.Issued(
            number=data["provider_number"],
            series=data.get("series", ""),
            atcud=data.get("atcud", ""),
            certification_ref=data.get("certification_ref", ""),
        ),
        actor,
    )
    return document


@transaction.atomic
def discard(hotel_id, pk, actor) -> None:
    """Give up on something that was never issued, freeing its charges."""
    document = _locked(hotel_id, pk)
    if document.status not in (Status.DRAFT, Status.FAILED):
        raise DomainError("invalid_status", "Only unissued documents.", status=409)
    audit.record(
        "fiscal.discarded",
        actor=actor,
        hotel_id=hotel_id,
        obj=document,
        changes={"gross": str(document.gross), "error": document.error},
    )
    document.status = Status.DISCARDED
    document.save(update_fields=["status", "updated_at"])


@transaction.atomic
def retry(hotel_id, pk, actor) -> FiscalDocument:
    document = _locked(hotel_id, pk)
    if document.status != Status.FAILED:
        raise DomainError("invalid_status", "Only failed documents are retried.", status=409)
    document.status, document.error = Status.SUBMITTING, ""
    document.save(update_fields=["status", "error", "updated_at"])
    audit.record("fiscal.retried", actor=actor, hotel_id=hotel_id, obj=document)
    outbox.publish("fiscal.issue", {"document_id": str(document.id)})
    return document


def _draft(document: FiscalDocument) -> dict:
    return {
        "type": document.type,
        "customer": document.customer,
        "currency": document.currency,
        "corrects": document.corrects.provider_number if document.corrects else None,
        "lines": [
            {f: str(getattr(line, f)) for f in _line_fields() if f != "folio_charge"}
            for line in document.lines.all()
        ],
    }


@outbox.handler("fiscal.issue")
def _submit(payload: dict) -> None:
    document = FiscalDocument.objects.select_for_update().get(pk=payload["document_id"])
    if document.status not in (Status.SUBMITTING, Status.UNKNOWN):
        return
    config = FiscalProviderConfig.objects.get(hotel_id=document.hotel_id)
    adapter = providers.available()[document.adapter](config)
    draft = _draft(document)
    key = str(document.id)
    attempt = document.submissions.count() + 1
    error, result = "", None
    try:
        # After an earlier attempt, look before sending: a second send could issue twice.
        if attempt > 1:
            result = adapter.find_by_key(key)
        if result is None and document.status == Status.UNKNOWN:
            outcome = Status.FAILED  # confirmed absent
        else:
            result = result or adapter.issue(draft, key)
            outcome = Status.ISSUED
    except providers.Rejected as refusal:
        outcome, error = Status.FAILED, str(refusal)[:300]
    except providers.NoAnswer:
        outcome, error = Status.UNKNOWN, "no_answer"
    FiscalSubmission.objects.create(
        hotel_id=document.hotel_id,
        document=document,
        attempt=attempt,
        request_hash=hashlib.sha256(json.dumps(draft, sort_keys=True).encode()).hexdigest(),
        status=outcome,
        response={"number": result.number} if result else {},
        error=error,
    )
    if outcome == Status.ISSUED:
        _mark_issued(document, result)
    else:
        document.status, document.error = outcome, error
        document.save(update_fields=["status", "error", "updated_at"])


def check_unknown() -> int:
    documents = FiscalDocument.objects.filter(status=Status.UNKNOWN)[:100]
    for document in documents:
        with transaction.atomic():
            try:
                _submit({"document_id": str(document.id)})
            except providers.NoAnswer:
                logger.warning("Invoicing provider still silent for %s", document.id)
    return len(documents)
