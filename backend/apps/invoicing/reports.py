"""What the accountant asks for, always one currency at a time."""

from collections import defaultdict
from decimal import Decimal

from apps.payments.models import Folio, FolioCharge

from . import services
from .models import FiscalDocument, FiscalDocumentLine

ZERO = Decimal("0.00")
ISSUED = ("issued", "credited")


def build(hotel_id, start, end) -> list[dict]:
    currencies = defaultdict(
        lambda: {
            "taxes": defaultdict(lambda: [ZERO, ZERO]),
            "tourist_tax": ZERO,
            "series": defaultdict(lambda: [0, ZERO]),
            "not_invoiced": ZERO,
            "folios_without_document": [],
        }
    )
    lines = FiscalDocumentLine.objects.filter(
        hotel_id=hotel_id,
        document__status__in=ISSUED,
        document__issued_at__date__range=(start, end),
    ).select_related("document")
    for line in lines:
        # Credit notes take away from what their invoice added.
        sign = -1 if line.document.type == "credit_note" else 1
        row = currencies[line.document.currency]["taxes"][(line.tax_code, line.tax_rate)]
        row[0] += sign * line.net
        row[1] += sign * line.tax
    for document in FiscalDocument.objects.filter(
        hotel_id=hotel_id, status__in=ISSUED, issued_at__date__range=(start, end)
    ):
        row = currencies[document.currency]["series"][(document.type, document.series)]
        row[0] += 1
        row[1] += document.gross
    for charge in FolioCharge.objects.filter(
        hotel_id=hotel_id, type="tourist_tax", service_date__range=(start, end)
    ):
        currencies[charge.currency]["tourist_tax"] += charge.gross
    folios = (
        Folio.objects.filter(hotel_id=hotel_id, charges__service_date__range=(start, end))
        .select_related("reservation")
        .distinct()
    )
    for folio in folios:
        outstanding = sum((c.gross for c in services.uninvoiced(folio)), ZERO)
        if not outstanding:
            continue
        data = currencies[folio.currency]
        data["not_invoiced"] += outstanding
        if not folio.fiscal_documents.filter(status__in=ISSUED).exists():
            data["folios_without_document"].append(
                {"reservation": folio.reservation_id, "reference": folio.reservation.reference}
            )
    return [
        {
            "currency": currency,
            "taxes": [
                {
                    "tax_code": code,
                    "tax_rate": f"{rate:.2f}",
                    "net": f"{net:.2f}",
                    "tax": f"{tax:.2f}",
                }
                for (code, rate), (net, tax) in sorted(data["taxes"].items())
            ],
            "series": [
                {"type": kind, "series": series, "count": count, "gross": f"{gross:.2f}"}
                for (kind, series), (count, gross) in sorted(data["series"].items())
            ],
            "tourist_tax": f"{data['tourist_tax']:.2f}",
            "not_invoiced": f"{data['not_invoiced']:.2f}",
            "folios_without_document": data["folios_without_document"][:200],
        }
        for currency, data in sorted(currencies.items())
    ]
