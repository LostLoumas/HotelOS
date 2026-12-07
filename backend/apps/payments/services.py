from datetime import date
from decimal import Decimal

from django.db.models import Sum

from .models import Folio, FolioCharge

LINE_TYPES = {
    "room": "room",
    "extra_guest": "room",
    "service": "service",
    "tourist_tax": "tourist_tax",
}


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


def reverse_charges(folio: Folio, source_id, actor=None) -> None:
    open_charges = FolioCharge.objects.select_for_update(of=("self",)).filter(
        folio=folio, source_id=source_id, reverses__isnull=True, reversal__isnull=True
    )
    FolioCharge.objects.bulk_create(
        FolioCharge(
            hotel_id=c.hotel_id,
            folio=folio,
            currency=c.currency,
            type=c.type,
            source_id=c.source_id,
            service_date=c.service_date,
            quantity=-c.quantity,
            unit_price=c.unit_price,
            net=-c.net,
            tax=-c.tax,
            gross=-c.gross,
            tax_rate_id=c.tax_rate_id,
            reverses=c,
            posted_by=actor,
        )
        for c in list(open_charges)
    )


def balance(folio: Folio) -> Decimal:
    """Charges only: payments arrive in Phase 4."""
    return folio.charges.aggregate(total=Sum("gross"))["total"] or Decimal("0.00")
