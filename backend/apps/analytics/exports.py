"""The rows behind the figures, to check them or give to an accountant. No guest names."""

import csv
import io
from zoneinfo import ZoneInfo

from apps.core.csvfile import safe_cell
from apps.reservations.models import ReservationRoom

from . import services
from .services import Filters


def _charges(hotel, f: Filters):
    yield ["date", "booking", "type", "quantity", "net", "tax", "gross", "currency", "reversal"]
    rows = services.charges(hotel, f).select_related("folio__reservation")
    for c in rows.order_by("service_date", "id"):
        yield [
            c.service_date,
            c.folio.reservation.reference,
            c.type,
            c.quantity,
            c.net,
            c.tax,
            c.gross,
            c.currency,
            "yes" if c.reverses_id else "",
        ]


def _payments(hotel, f: Filters):
    yield ["date", "booking", "kind", "method", "amount", "currency"]
    zone = ZoneInfo(hotel.timezone or "UTC")
    rows = [
        (p.paid_at, p.folio.reservation.reference, "payment", p.method, p.amount, p.currency)
        for p in services.payments(hotel, f).select_related("folio__reservation")
    ]
    rows += [
        (
            r.completed_at,
            r.payment.folio.reservation.reference,
            "refund",
            r.payment.method,
            -r.amount,
            r.currency,
        )
        for r in services.refunds(hotel, f).select_related("payment__folio__reservation")
    ]
    for at, *rest in sorted(rows, key=lambda row: row[0]):
        yield [at.astimezone(zone).date(), *rest]


def _reservations(hotel, f: Filters):
    yield [
        "booking",
        "status",
        "source",
        "booked_on",
        "arrival",
        "departure",
        "nights",
        "room_type",
        "currency",
    ]
    zone = ZoneInfo(hotel.timezone or "UTC")
    rows = ReservationRoom.objects.filter(hotel=hotel, check_in__range=(f.start, f.end))
    if f.category:
        rows = rows.filter(category_id=f.category)
    if f.status:
        rows = rows.filter(status=f.status)
    if f.currency:
        rows = rows.filter(reservation__currency=f.currency)
    for line in rows.select_related("reservation", "category").order_by("check_in", "id"):
        yield [
            line.reservation.reference,
            line.status,
            line.reservation.source,
            line.reservation.created_at.astimezone(zone).date(),
            line.check_in,
            line.check_out,
            (line.check_out - line.check_in).days,
            line.category.code,
            line.reservation.currency,
        ]


REPORTS = {"charges": _charges, "payments": _payments, "reservations": _reservations}


def build(hotel, report: str, f: Filters) -> str:
    out = io.StringIO()
    writer = csv.writer(out)
    for row in REPORTS[report](hotel, f):
        # Numbers keep their minus sign; only text can smuggle in a formula.
        writer.writerow([safe_cell(v) if isinstance(v, str) else v for v in row])
    return out.getvalue()
