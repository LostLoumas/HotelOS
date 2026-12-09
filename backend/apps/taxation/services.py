from datetime import date
from decimal import ROUND_HALF_UP, Decimal

from django.db.models import Q

from apps.core.errors import DomainError
from apps.core.money import CENT

from .models import TaxCategory, TaxJurisdiction, TaxRate, TouristTaxRule

DEFAULT_CATEGORIES = {
    "accommodation": ("Alojamento", "Accommodation"),
    "food": ("Alimentação", "Food"),
    "beverage": ("Bebidas", "Beverages"),
    "spa": ("Spa", "Spa"),
    "transport": ("Transporte", "Transport"),
    "other": ("Outros", "Other"),
}


def ensure_defaults(hotel) -> None:
    """Categories and jurisdictions only. Rates are never seeded."""
    if not hotel.country_code:
        return
    for code, (pt, en) in DEFAULT_CATEGORIES.items():
        TaxCategory.objects.get_or_create(
            hotel=hotel, code=code, defaults={"name": {"pt-PT": pt, "en": en}}
        )
    for municipality in {"", hotel.municipality.strip()}:
        TaxJurisdiction.objects.get_or_create(
            hotel=hotel, country_code=hotel.country_code, municipality=municipality
        )


def _in_force(queryset, hotel, day: date):
    queryset = queryset.filter(
        Q(valid_to__isnull=True) | Q(valid_to__gte=day),
        hotel=hotel,
        valid_from__lte=day,
        jurisdiction__country_code=hotel.country_code,
        jurisdiction__municipality__in=["", hotel.municipality.strip()],
    )
    if hotel.status == "live":
        queryset = queryset.filter(verified_at__isnull=False)
    # A municipal row takes precedence over a national one.
    return queryset.order_by("-jurisdiction__municipality")


class TaxResolver:
    """Resolves rates for one calculation, remembering lookups."""

    def __init__(self, hotel):
        self.hotel = hotel
        self._cache: dict = {}
        self.used_unverified = False

    def rate(self, category_id, day: date) -> TaxRate:
        key = (category_id, day)
        if key not in self._cache:
            found = _in_force(
                TaxRate.objects.filter(category_id=category_id), self.hotel, day
            ).first()
            if not found:
                # A missing rate blocks the sale. Zero is never assumed.
                raise DomainError(
                    "tax_rate_missing", f"No tax rate applies on {day.isoformat()}.", status=409
                )
            self._cache[key] = found
        found = self._cache[key]
        self.used_unverified |= found.verified_at is None
        return found

    def accommodation_category(self):
        category = TaxCategory.objects.filter(hotel=self.hotel, code="accommodation").first()
        if not category:
            raise DomainError("tax_rate_missing", "No accommodation tax category.", status=409)
        return category.id

    def tourist_rule(self, day: date) -> TouristTaxRule | None:
        rule = _in_force(TouristTaxRule.objects.all(), self.hotel, day).first()
        if rule and rule.months and day.month not in rule.months:
            return None
        if rule:
            self.used_unverified |= rule.verified_at is None
        return rule


def split_tax(amount: Decimal, rate: Decimal, inclusive: bool) -> tuple[Decimal, Decimal, Decimal]:
    """(net, tax, gross) of one line, rounded half-up."""
    factor = rate / Decimal(100)
    if inclusive:
        gross = amount.quantize(CENT, ROUND_HALF_UP)
        net = (gross / (1 + factor)).quantize(CENT, ROUND_HALF_UP)
        return net, gross - net, gross
    net = amount.quantize(CENT, ROUND_HALF_UP)
    tax = (net * factor).quantize(CENT, ROUND_HALF_UP)
    return net, tax, net + tax
