"""Hotel figures, read straight from the transactional tables.

Money comes from the bill itself (charges, payments, refunds), so a report cannot disagree
with the ledger. Every money figure belongs to one currency; nothing is converted or added
across currencies.
"""

from collections import Counter, defaultdict
from dataclasses import dataclass, replace
from datetime import date, datetime, time, timedelta
from decimal import ROUND_HALF_UP, Decimal
from zoneinfo import ZoneInfo

from django.db.models import Count, Sum

from apps.availability import services as availability
from apps.availability.models import RoomAllocation
from apps.housekeeping.models import Task
from apps.maintenance.models import MaintenanceRequest
from apps.payments.models import RECEIVED, FolioCharge, Payment, Refund
from apps.reservations import stay as desk
from apps.reservations.models import UNCONFIRMED, Reservation, ReservationRoom, Status
from apps.rooms.models import Room, RoomCategory

ZERO = Decimal("0.00")
SOLD = (Status.CONFIRMED, Status.CHECKED_IN, Status.CHECKED_OUT)
DECIDED = (*SOLD, Status.CANCELLED, Status.NO_SHOW)
REVENUE = ("room", "service", "penalty", "adjustment")


@dataclass(frozen=True)
class Filters:
    start: date
    end: date  # included
    currency: str = ""
    category: object = None
    status: str = ""


def _money(value: Decimal) -> str:
    return f"{value:.2f}"


def _ratio(top, bottom, places="0.01") -> str | None:
    if not bottom:
        return None
    return str((Decimal(top) / Decimal(bottom)).quantize(Decimal(places), ROUND_HALF_UP))


def _percent(part, whole) -> str | None:
    return _ratio(part * 100, whole, "0.1")


def _instants(hotel, f: Filters) -> tuple[datetime, datetime]:
    """The period as moments in the hotel's own timezone."""
    zone = ZoneInfo(hotel.timezone or "UTC")
    return (
        datetime.combine(f.start, time.min, zone),
        datetime.combine(f.end + timedelta(days=1), time.min, zone),
    )


def _lines(hotel, f: Filters):
    queryset = ReservationRoom.objects.filter(hotel=hotel)
    if f.category:
        queryset = queryset.filter(category_id=f.category)
    if f.status:
        queryset = queryset.filter(status=f.status)
    return queryset


def charges(hotel, f: Filters):
    queryset = FolioCharge.objects.filter(hotel=hotel, service_date__range=(f.start, f.end))
    if f.currency:
        queryset = queryset.filter(currency=f.currency)
    if f.category or f.status:
        queryset = queryset.filter(source_id__in=_lines(hotel, f).values("id"))
    return queryset


def _by_booking(hotel, f: Filters, queryset, path: str):
    """Money moves per booking, not per room: a group counts if any of its rooms matches."""
    if f.currency:
        queryset = queryset.filter(currency=f.currency)
    if f.category or f.status:
        queryset = queryset.filter(**{f"{path}__in": _lines(hotel, f).values("reservation_id")})
    return queryset


def payments(hotel, f: Filters):
    start, end = _instants(hotel, f)
    queryset = Payment.objects.filter(
        hotel=hotel, status__in=RECEIVED, paid_at__gte=start, paid_at__lt=end
    )
    return _by_booking(hotel, f, queryset, "folio__reservation_id")


def refunds(hotel, f: Filters):
    start, end = _instants(hotel, f)
    queryset = Refund.objects.filter(
        hotel=hotel,
        status=Refund.Status.SUCCEEDED,
        completed_at__gte=start,
        completed_at__lt=end,
    )
    return _by_booking(hotel, f, queryset, "payment__folio__reservation_id")


# ---- money ------------------------------------------------------------------------------------


def _grouped(queryset, *by, field="amount") -> list[tuple]:
    rows = queryset.order_by().values(*by).annotate(total=Sum(field))
    return [(*(row[key] for key in by), row["total"]) for row in rows]


def _balances(hotel, f: Filters) -> dict:
    """What each bill still owes right now, whatever period is selected."""
    owed = defaultdict(Decimal)
    for folio, total in _grouped(
        FolioCharge.objects.filter(hotel=hotel), "folio_id", field="gross"
    ):
        owed[folio] += total
    received = Payment.objects.filter(hotel=hotel, status__in=RECEIVED)
    for folio, total in _grouped(received, "folio_id"):
        owed[folio] -= total
    returned = Refund.objects.filter(hotel=hotel, status=Refund.Status.SUCCEEDED)
    for folio, total in _grouped(returned, "payment__folio_id"):
        owed[folio] += total

    bookings = Reservation.objects.filter(hotel=hotel)
    if f.category or f.status:
        bookings = bookings.filter(id__in=_lines(hotel, f).values("reservation_id"))
    in_house = set(
        ReservationRoom.objects.filter(hotel=hotel, status=Status.CHECKED_IN).values_list(
            "reservation_id", flat=True
        )
    )
    result = defaultdict(
        lambda: dict.fromkeys(("departed", "in_house", "upcoming", "credit"), ZERO)
    )
    for folio, currency, reservation, status in bookings.values_list(
        "folios__id", "folios__currency", "id", "status"
    ):
        amount = owed.get(folio, ZERO)
        if not amount or (f.currency and currency != f.currency):
            continue
        if amount < 0:
            result[currency]["credit"] -= amount
        elif reservation in in_house:
            result[currency]["in_house"] += amount
        elif status in (Status.CHECKED_OUT, Status.CANCELLED, Status.NO_SHOW):
            result[currency]["departed"] += amount
        else:
            result[currency]["upcoming"] += amount
    return result


def _net_revenue(hotel, f: Filters) -> dict:
    queryset = charges(hotel, f).filter(type__in=REVENUE)
    return dict(_grouped(queryset, "currency", field="net"))


def _by_category(hotel, f: Filters, currency: str) -> list[dict]:
    totals = _grouped(
        charges(hotel, f).filter(currency=currency, type="room"), "source_id", field="net"
    )
    categories = dict(
        ReservationRoom.objects.filter(id__in=[source for source, _ in totals]).values_list(
            "id", "category_id"
        )
    )
    revenue = defaultdict(Decimal)
    for source, total in totals:
        revenue[categories.get(source)] += total
    names = {c.id: c.name for c in RoomCategory.objects.filter(hotel=hotel)}
    return [
        {"category": key, "name": names.get(key, {}), "room_revenue": _money(value)}
        for key, value in sorted(revenue.items(), key=lambda item: -item[1])
    ]


def financial(hotel, f: Filters) -> list[dict]:
    today = availability.business_date(hotel)
    sums = (
        charges(hotel, f)
        .order_by()
        .values("currency", "type")
        .annotate(net=Sum("net"), tax=Sum("tax"), gross=Sum("gross"))
    )
    ledger = defaultdict(dict)
    for row in sums:
        ledger[row["currency"]][row["type"]] = row
    received = defaultdict(dict)
    for currency, method, total in _grouped(payments(hotel, f), "currency", "method"):
        received[currency][method] = total
    returned = dict(_grouped(refunds(hotel, f), "currency"))
    balances = _balances(hotel, f)
    to_date = {
        key: _net_revenue(hotel, replace(f, start=start, end=today))
        for key, start in (
            ("today", today),
            ("month", today.replace(day=1)),
            ("year", today.replace(month=1, day=1)),
        )
    }

    currencies = set(ledger) | set(received) | set(returned) | set(balances)
    currencies.update(*to_date.values())
    currencies.add(f.currency or hotel.default_currency)
    result = []
    for currency in sorted(c for c in currencies if c):
        rows = ledger.get(currency, {})
        revenue = {kind: rows.get(kind, {}).get("net", ZERO) for kind in REVENUE}
        paid = sum(received.get(currency, {}).values(), ZERO)
        back = returned.get(currency, ZERO)
        owed = balances[currency]
        result.append(
            {
                "currency": currency,
                "revenue": {
                    **{kind: _money(value) for kind, value in revenue.items()},
                    "total": _money(sum(revenue.values(), ZERO)),
                },
                "tax": _money(sum((rows.get(k, {}).get("tax", ZERO) for k in REVENUE), ZERO)),
                "tourist_tax": _money(rows.get("tourist_tax", {}).get("gross", ZERO)),
                "charged": _money(sum((row["gross"] for row in rows.values()), ZERO)),
                "received": _money(paid),
                "received_by_method": [
                    {"method": method, "amount": _money(total)}
                    for method, total in sorted(received.get(currency, {}).items())
                ],
                "refunded": _money(back),
                "net_received": _money(paid - back),
                "owed": {
                    **{key: _money(value) for key, value in owed.items()},
                    "total": _money(owed["departed"] + owed["in_house"] + owed["upcoming"]),
                },
                "by_category": _by_category(hotel, f, currency),
                **{key: _money(value.get(currency, ZERO)) for key, value in to_date.items()},
            }
        )
    return result


# ---- rooms ------------------------------------------------------------------------------------


def _days(start: date, end: date):
    """Every day from start up to, not including, end."""
    for offset in range((end - start).days):
        yield start + timedelta(days=offset)


def _unsellable(hotel, f: Filters, rooms: dict) -> set[tuple]:
    """(room, night) pairs that could not be sold."""
    end = f.end + timedelta(days=1)
    today = availability.business_date(hotel)
    zone = ZoneInfo(hotel.timezone or "UTC")
    nights = set()
    blocks = RoomAllocation.objects.filter(
        hotel=hotel,
        kind=RoomAllocation.Kind.BLOCK,
        room_id__in=rooms,
        stay__overlap=availability.stay_range(f.start, end),
    )
    for block in blocks:
        last = block.stay.upper or end
        if block.released_at:
            # A block lifted early only counts for the nights it really covered.
            last = min(last, block.released_at.astimezone(zone).date())
        first = max(block.stay.lower or f.start, f.start)
        nights.update((block.room_id, day) for day in _days(first, min(last, end)))
    # Out of service has no history, so it counts from today on.
    for room, state in rooms.items():
        if state != Room.ServiceState.IN_SERVICE:
            nights.update((room, day) for day in _days(max(f.start, today), end))
    return nights


def _occupancy(hotel, f: Filters) -> tuple[int, int, Counter]:
    """Nights that could be sold, nights sold, and nights sold per currency."""
    rooms = Room.objects.filter(hotel=hotel)
    if f.category:
        rooms = rooms.filter(category_id=f.category)
    rooms = dict(rooms.values_list("id", "service_state"))
    end = f.end + timedelta(days=1)
    available = len(rooms) * (end - f.start).days - len(_unsellable(hotel, f, rooms))
    sold = Counter()
    stays = _lines(hotel, f).filter(status__in=SOLD, check_in__lt=end, check_out__gt=f.start)
    if f.currency:
        stays = stays.filter(reservation__currency=f.currency)
    for check_in, check_out, currency in stays.values_list(
        "check_in", "check_out", "reservation__currency"
    ):
        sold[currency] += (min(check_out, end) - max(check_in, f.start)).days
    return available, sum(sold.values()), sold


def performance(hotel, f: Filters, *, with_money: bool) -> dict:
    available, sold_total, sold = _occupancy(hotel, f)
    arriving = (
        _lines(hotel, f)
        .filter(check_in__range=(f.start, f.end), status__in=DECIDED)
        # An online booking that was never paid for was abandoned, not cancelled.
        .exclude(reservation__cancel_reason="expired")
    )
    if f.currency:
        arriving = arriving.filter(reservation__currency=f.currency)
    rows = list(
        arriving.values_list(
            "status", "check_in", "check_out", "reservation_id", "reservation__source"
        )
    )
    stayed = [(out - into).days for status, into, out, *_ in rows if status in SOLD]
    cancelled = sum(1 for row in rows if row[0] == Status.CANCELLED)
    no_show = sum(1 for row in rows if row[0] == Status.NO_SHOW)
    sources = Counter(source for _, source in {(row[3], row[4]) for row in rows if row[0] in SOLD})

    money = []
    if with_money:
        revenue = dict(_grouped(charges(hotel, f).filter(type="room"), "currency", field="net"))
        for currency in sorted(set(revenue) | set(sold)):
            total = revenue.get(currency, ZERO)
            money.append(
                {
                    "currency": currency,
                    "room_revenue": _money(total),
                    "nights": sold[currency],
                    "adr": _ratio(total, sold[currency]),
                    "revpar": _ratio(total, available),
                }
            )
    return {
        "available_nights": available,
        "sold_nights": sold_total,
        "occupancy": _percent(sold_total, available),
        "average_stay": _ratio(sum(stayed), len(stayed), "0.1"),
        "bookings": len(rows),
        "cancelled": cancelled,
        "no_show": no_show,
        "cancellation_rate": _percent(cancelled, len(rows)),
        "sources": [{"source": s, "bookings": n} for s, n in sources.most_common()],
        "currencies": money,
    }


# ---- the day and the operation ----------------------------------------------------------------


def today(hotel) -> dict:
    day = availability.business_date(hotel)
    f = Filters(day, day)
    start, end = _instants(hotel, f)
    rooms = dict(Room.objects.filter(hotel=hotel).values_list("id", "service_state"))
    closed = {room for room, _ in _unsellable(hotel, f, rooms)}
    occupied = set(desk.occupied_rooms(hotel.id))
    claimed = set(
        availability.live(RoomAllocation.objects.filter(hotel=hotel))
        .filter(stay__contains=day)
        .values_list("room_id", flat=True)
    )
    lines = ReservationRoom.objects.filter(hotel=hotel)
    available, sold, _ = _occupancy(hotel, f)
    return {
        "date": day,
        "rooms": len(rooms),
        "occupied": len(occupied),
        "available": len(set(rooms) - claimed - closed - occupied),
        "out_of_order": len(closed),
        "arrivals_expected": lines.filter(check_in=day, status=Status.CONFIRMED).count(),
        "arrivals_done": lines.filter(arrived_at__gte=start, arrived_at__lt=end).count(),
        "departures_expected": lines.filter(check_out__lte=day, status=Status.CHECKED_IN).count(),
        "departures_done": lines.filter(departed_at__gte=start, departed_at__lt=end).count(),
        "pending_reservations": Reservation.objects.filter(
            hotel=hotel, status__in=UNCONFIRMED
        ).count(),
        "occupancy": _percent(sold, available),
    }


def activity(hotel, f: Filters) -> dict:
    start, end = _instants(hotel, f)
    lines = _lines(hotel, f)
    tasks = Task.objects.filter(hotel=hotel, date__range=(f.start, f.end))
    requests = MaintenanceRequest.objects.filter(hotel=hotel)
    if f.category:
        tasks = tasks.filter(room__category_id=f.category)
        requests = requests.filter(room__category_id=f.category)
    unresolved = requests.filter(
        status__in=(MaintenanceRequest.Status.OPEN, MaintenanceRequest.Status.IN_PROGRESS)
    )
    return {
        "arrivals": lines.filter(arrived_at__gte=start, arrived_at__lt=end).count(),
        "departures": lines.filter(departed_at__gte=start, departed_at__lt=end).count(),
        "no_shows": lines.filter(status=Status.NO_SHOW, check_in__range=(f.start, f.end)).count(),
        "tasks": list(
            tasks.order_by("type", "status").values("type", "status").annotate(count=Count("id"))
        ),
        "maintenance_opened": requests.filter(created_at__gte=start, created_at__lt=end).count(),
        "maintenance_resolved": requests.filter(
            resolved_at__gte=start, resolved_at__lt=end
        ).count(),
        "maintenance_open": list(
            unresolved.order_by("priority").values("priority").annotate(count=Count("id"))
        ),
    }
