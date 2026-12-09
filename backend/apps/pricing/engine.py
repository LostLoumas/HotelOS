"""Server-side price of one room stay. Reads configuration, writes nothing."""

from dataclasses import dataclass, field
from datetime import date, timedelta
from decimal import ROUND_HALF_UP, Decimal

from apps.core.errors import DomainError
from apps.core.money import CENT
from apps.services.models import Service
from apps.taxation.services import TaxResolver, split_tax

from .models import Promotion, RatePlan, RateRule

MAX_NIGHTS = 90
ZERO = Decimal("0.00")


@dataclass(frozen=True)
class StayRequest:
    category: object
    rate_plan: RatePlan
    check_in: date
    check_out: date
    adults: int
    children_ages: tuple[int, ...] = ()
    services: tuple[tuple[object, int], ...] = ()  # (service id, quantity)
    promo_code: str = ""
    tourist_exempt: int = 0
    # Set when nights are added to a stay already under way.
    nights_before: int = 0
    tourist_nights_before: int = 0


@dataclass
class _Lines:
    inclusive: bool
    items: list = field(default_factory=list)

    def add(self, kind, day, quantity, unit_price, rate_row=None, **extra):
        amount = (Decimal(unit_price) * quantity).quantize(CENT, ROUND_HALF_UP)
        if rate_row is None:
            net, tax, gross = amount, ZERO, amount
        else:
            net, tax, gross = split_tax(amount, rate_row.rate, self.inclusive)
        self.items.append(
            {
                "type": kind,
                "date": day.isoformat(),
                "quantity": quantity,
                "unit_price": f"{Decimal(unit_price):.2f}",
                "net": f"{net:.2f}",
                "tax": f"{tax:.2f}",
                "gross": f"{gross:.2f}",
                "tax_rate_id": str(rate_row.id) if rate_row else None,
                "tax_code": rate_row.tax_code if rate_row else None,
                "tax_rate": str(rate_row.rate) if rate_row else None,
                **extra,
            }
        )


def nights(check_in: date, check_out: date) -> list[date]:
    return [check_in + timedelta(days=i) for i in range((check_out - check_in).days)]


def check_occupancy(category, adults: int, children_ages) -> None:
    if (
        adults < 1
        or adults > category.max_adults
        or len(children_ages) > category.max_children
        or adults + len(children_ages) > category.max_occupancy
    ):
        raise DomainError("occupancy_exceeded", "Too many guests for this room.", status=409)


def _check_stay(stay: StayRequest) -> list[date]:
    plan = stay.rate_plan
    length = (stay.check_out - stay.check_in).days
    if not 1 <= length <= MAX_NIGHTS:
        raise DomainError("invalid_dates", f"A stay is 1 to {MAX_NIGHTS} nights.")
    if not plan.is_active:
        raise DomainError("rate_unavailable", "This rate plan is not active.", status=409)
    whole = stay.nights_before + length
    if whole < plan.min_stay or (plan.max_stay and whole > plan.max_stay):
        raise DomainError(
            "stay_length", "This rate does not allow that length of stay.", status=409
        )
    check_occupancy(stay.category, stay.adults, stay.children_ages)
    return nights(stay.check_in, stay.check_out)


def _rule_for(rules, day: date) -> RateRule:
    matching = [
        r
        for r in rules
        if (r.start_date is None or r.start_date <= day)
        and (r.end_date is None or day <= r.end_date)
        and (not r.weekdays or day.isoweekday() in r.weekdays)
    ]
    if not matching:
        raise DomainError("rate_unavailable", f"No price for {day.isoformat()}.", status=409)
    return max(matching, key=lambda r: r.priority)


def nightly_price(rules, day: date) -> Decimal | None:
    """The listed price of one night, or None when the rate has none."""
    try:
        return _rule_for(rules, day).nightly_price
    except DomainError:
        return None


def _extra_guest_fee(stay: StayRequest, fees) -> Decimal:
    """Per night. Base places go to adults first, then to the oldest children."""
    base = stay.category.base_occupancy
    extra_adults = max(0, stay.adults - base)
    places_left = max(0, base - stay.adults)
    paying_children = sorted(stay.children_ages, reverse=True)[places_left:]
    total = ZERO
    guests = [("adult", None)] * extra_adults + [("child", age) for age in paying_children]
    for guest_type, age in guests:
        band = next(
            (
                f
                for f in fees
                if f.guest_type == guest_type and (age is None or f.age_from <= age <= f.age_to)
            ),
            None,
        )
        if band:
            total += band.amount
    return total


def _promotion(hotel, stay: StayRequest, today: date) -> Promotion | None:
    if not stay.promo_code:
        return None
    promo = Promotion.objects.filter(
        hotel=hotel, code__iexact=stay.promo_code.strip(), is_active=True
    ).first()
    length = (stay.check_out - stay.check_in).days
    last_night = stay.check_out - timedelta(days=1)
    valid = (
        promo
        and (promo.book_from is None or promo.book_from <= today)
        and (promo.book_to is None or today <= promo.book_to)
        and (promo.stay_from is None or promo.stay_from <= stay.check_in)
        and (promo.stay_to is None or last_night <= promo.stay_to)
        and length >= promo.min_nights
        and (promo.usage_limit is None or promo.used_count < promo.usage_limit)
        and (promo.discount_type == "percent" or promo.currency == stay.rate_plan.currency)
    )
    if not valid:
        raise DomainError("promotion_invalid", "This code does not apply.", status=409)
    return promo


def _spread(total: Decimal, over: list[Decimal]) -> list[Decimal]:
    """Share a fixed discount over nights in proportion to price, to the cent."""
    whole = sum(over)
    total = min(total, whole)
    shares, given = [], ZERO
    for index, amount in enumerate(over):
        if index == len(over) - 1:
            share = total - given
        else:
            share = (total * amount / whole).quantize(CENT, ROUND_HALF_UP) if whole else ZERO
        shares.append(share)
        given += share
    return shares


def _service_quantity(service, units: int, stay: StayRequest, length: int) -> int:
    people = stay.adults + len(stay.children_ages)
    return (
        units
        * {
            "per_stay": 1,
            "per_unit": 1,
            "per_night": length,
            "per_person": people,
            "per_person_night": people * length,
        }[service.price_basis]
    )


def _deposit(policy, room_gross: list[Decimal], total: Decimal, check_in: date, today: date):
    if not policy:
        return None
    if policy.type == "percent":
        amount = (total * policy.value / 100).quantize(CENT, ROUND_HALF_UP)
    elif policy.type == "nights":
        amount = sum(room_gross[: int(policy.value)], ZERO)
    else:
        amount = policy.value
    due = today
    if policy.due_days_before is not None:
        due = max(today, check_in - timedelta(days=policy.due_days_before))
    return {"amount": f"{min(amount, total):.2f}", "due_on": due.isoformat()}


def extra_line(hotel, service: Service, quantity: int, day: date) -> dict:
    """One service added to a bill during the stay, taxed as on that day."""
    lines = _Lines(hotel.settings.prices_include_tax)
    rate = TaxResolver(hotel).rate(service.tax_category_id, day)
    lines.add("service", day, quantity, service.price, rate, name=service.name)
    return lines.items[0]


def price(hotel, stay: StayRequest, today: date, resolver: TaxResolver | None = None) -> dict:
    days = _check_stay(stay)
    plan = stay.rate_plan
    resolver = resolver or TaxResolver(hotel)
    inclusive = hotel.settings.prices_include_tax
    rules = list(RateRule.objects.filter(rate_plan=plan, category=stay.category))
    fee = _extra_guest_fee(stay, list(plan.fees.all()))

    chosen = [_rule_for(rules, day) for day in days]
    if chosen[0].closed_to_arrival and not stay.nights_before:
        raise DomainError("closed_to_arrival", "No arrivals on that date.", status=409)
    list_prices = [rule.nightly_price for rule in chosen]

    discounted = list(list_prices)
    length_discount = (
        plan.length_discounts.filter(min_nights__lte=len(days)).order_by("-min_nights").first()
    )
    if length_discount:
        keep = (100 - length_discount.percent) / 100
        discounted = [(p * keep).quantize(CENT, ROUND_HALF_UP) for p in discounted]
    promo = _promotion(hotel, stay, today)
    if promo and promo.discount_type == "percent":
        keep = max(ZERO, 100 - promo.value) / 100
        discounted = [(p * keep).quantize(CENT, ROUND_HALF_UP) for p in discounted]
    elif promo:
        discounted = [
            p - share for p, share in zip(discounted, _spread(promo.value, discounted), strict=True)
        ]

    lines = _Lines(inclusive)
    accommodation = resolver.accommodation_category()
    room_gross, room_net = [], []
    for day, listed, final, rule in zip(days, list_prices, discounted, chosen, strict=True):
        rate = resolver.rate(accommodation, day)
        lines.add("room", day, 1, final, rate, list_price=f"{listed:.2f}", rule_id=str(rule.id))
        room_gross.append(Decimal(lines.items[-1]["gross"]))
        room_net.append(Decimal(lines.items[-1]["net"]))
        if fee:
            lines.add("extra_guest", day, 1, fee, rate)

    wanted = dict(stay.services)
    found = {s.id: s for s in Service.objects.filter(hotel=hotel, id__in=wanted, is_active=True)}
    for service_id, units in wanted.items():
        service = found.get(service_id)
        if not service or units < 1:
            raise DomainError("service_unavailable", "That service is not available.", status=409)
        if service.currency != plan.currency:
            # Never converted silently.
            raise DomainError("currency_mismatch", "Service priced in another currency.", 409)
        lines.add(
            "service",
            stay.check_in,
            _service_quantity(service, units, stay, len(days)),
            service.price,
            resolver.rate(service.tax_category_id, stay.check_in),
            service_id=str(service.id),
            name=service.name,
        )
    before_tourist = sum((Decimal(line["gross"]) for line in lines.items), ZERO)

    _tourist_tax(stay, days, room_net, resolver, lines)

    def total(key):
        return sum((Decimal(line[key]) for line in lines.items), ZERO)

    return {
        "currency": plan.currency,
        "check_in": stay.check_in.isoformat(),
        "check_out": stay.check_out.isoformat(),
        "nights": len(days),
        "category_id": str(stay.category.id),
        "rate_plan_id": str(plan.id),
        "prices_include_tax": inclusive,
        "lines": lines.items,
        "net": f"{total('net'):.2f}",
        "tax": f"{total('tax'):.2f}",
        "total": f"{total('gross'):.2f}",
        "deposit": _deposit(plan.deposit_policy, room_gross, before_tourist, stay.check_in, today),
        "cancellation": {
            "tiers": plan.cancellation_policy.tiers,
            "no_show_percent": str(plan.cancellation_policy.no_show_percent),
        },
        "promotion_id": str(promo.id) if promo else None,
        "length_discount_percent": str(length_discount.percent) if length_discount else None,
        "unverified_tax": resolver.used_unverified,
    }


def _tourist_tax(stay, days, room_net, resolver, lines) -> None:
    charged_nights = stay.tourist_nights_before
    for day, net in zip(days, room_net, strict=True):
        rule = resolver.tourist_rule(day)
        if not rule or (rule.max_nights and charged_nights >= rule.max_nights):
            continue
        if rule.currency != stay.rate_plan.currency:
            raise DomainError("currency_mismatch", "Tourist tax is in another currency.", 409)
        persons = stay.adults + sum(1 for age in stay.children_ages if age >= rule.min_age)
        persons = max(0, persons - stay.tourist_exempt)
        if rule.basis == "person_night":
            quantity, unit = persons, rule.amount
        elif rule.basis == "room_night":
            quantity, unit = int(persons > 0), rule.amount
        else:
            quantity = int(persons > 0)
            unit = (net * rule.amount / 100).quantize(CENT, ROUND_HALF_UP)
        if not quantity:
            continue
        charged_nights += 1
        rate = resolver.rate(rule.vat_category_id, day) if rule.vat_category_id else None
        # The municipal amount is fixed: any VAT on it is added, never carved out of it.
        previous, lines.inclusive = lines.inclusive, False
        lines.add("tourist_tax", day, quantity, unit, rate, rule_id=str(rule.id))
        lines.inclusive = previous


def no_show_penalty(snapshot: dict) -> Decimal:
    """The share of the accommodation charges agreed for a guest who never arrives."""
    room = sum(
        (
            Decimal(line["gross"])
            for line in snapshot["lines"]
            if line["type"] in ("room", "extra_guest")
        ),
        ZERO,
    )
    percent = Decimal(snapshot["cancellation"]["no_show_percent"])
    return (room * percent / 100).quantize(CENT, ROUND_HALF_UP)


def cancellation_penalty(snapshot: dict, today: date) -> Decimal:
    """Penalty for cancelling on `today`, from the terms stored with the booking.

    A tier applies when fewer than `days_before` days remain; the narrowest tier wins.
    Percentages are of the accommodation charges. The tourist tax is never penalised.
    """
    remaining = (date.fromisoformat(snapshot["check_in"]) - today).days
    tiers = [t for t in snapshot["cancellation"]["tiers"] if remaining < t["days_before"]]
    if not tiers:
        return ZERO
    tier = min(tiers, key=lambda t: t["days_before"])
    room_lines = [
        Decimal(line["gross"])
        for line in snapshot["lines"]
        if line["type"] in ("room", "extra_guest")
    ]
    per_night = [Decimal(line["gross"]) for line in snapshot["lines"] if line["type"] == "room"]
    value = Decimal(str(tier["value"]))
    if tier["penalty_type"] == "percent":
        amount = (sum(room_lines, ZERO) * value / 100).quantize(CENT, ROUND_HALF_UP)
    elif tier["penalty_type"] == "nights":
        amount = sum(per_night[: int(value)], ZERO)
    else:
        amount = value
    return min(amount, sum(room_lines, ZERO))
