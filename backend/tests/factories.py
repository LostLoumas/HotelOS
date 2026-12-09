"""A small configured hotel. Tax figures here are test values, not legal rates."""

from datetime import date, timedelta
from decimal import Decimal

from apps.hotels.models import Hotel
from apps.pricing.models import CancellationPolicy, RatePlan, RateRule
from apps.rooms.models import Room, RoomCategory
from apps.taxation import services as taxation
from apps.taxation.models import TaxCategory, TaxJurisdiction, TaxRate

from .conftest import build_hotel


def next_thursday() -> date:
    day = date.today() + timedelta(days=30)
    return day + timedelta(days=(3 - day.weekday()) % 7)


class World:
    def __init__(self, *, rooms=2, country="PT", currency="EUR", inclusive=True, rate="6"):
        self.hotel = build_hotel()
        Hotel.objects.filter(pk=self.hotel.pk).update(
            name="Casa",
            country_code=country,
            default_currency=currency,
            default_locale="pt-PT",
            timezone="Europe/Lisbon" if country == "PT" else "Africa/Luanda",
            municipality="Porto",
        )
        self.hotel = Hotel.objects.get(pk=self.hotel.pk)
        self.hotel.settings.prices_include_tax = inclusive
        self.hotel.settings.save()
        taxation.ensure_defaults(self.hotel)
        self.national = TaxJurisdiction.objects.get(hotel=self.hotel, municipality="")
        self.city = TaxJurisdiction.objects.get(hotel=self.hotel, municipality="Porto")
        self.accommodation = self.tax("accommodation", rate)
        self.category = RoomCategory.objects.create(
            hotel=self.hotel,
            code="DBL",
            slug="double",
            name={"en": "Double"},
            max_adults=3,
            max_children=2,
            max_occupancy=4,
            base_occupancy=2,
        )
        self.rooms = [
            Room.objects.create(hotel=self.hotel, category=self.category, number=str(101 + i))
            for i in range(rooms)
        ]
        self.policy = CancellationPolicy.objects.create(
            hotel=self.hotel,
            name={"en": "Flexible"},
            tiers=[
                {"days_before": 7, "penalty_type": "percent", "value": "50"},
                {"days_before": 2, "penalty_type": "percent", "value": "100"},
            ],
        )
        self.plan = RatePlan.objects.create(
            hotel=self.hotel,
            code="bar",
            name={"en": "Best rate"},
            currency=currency,
            cancellation_policy=self.policy,
        )
        self.rule("100")
        self.start = next_thursday()

    def tax(self, category, rate, jurisdiction=None, **extra):
        extra.setdefault("valid_from", date(2020, 1, 1))
        return TaxRate.objects.create(
            hotel=self.hotel,
            jurisdiction=jurisdiction or self.national,
            category=TaxCategory.objects.get(hotel=self.hotel, code=category),
            tax_code="TEST",
            rate=Decimal(rate),
            **extra,
        )

    def rule(self, price, **extra):
        return RateRule.objects.create(
            hotel=self.hotel,
            rate_plan=self.plan,
            category=self.category,
            kind="standard",
            nightly_price=Decimal(price),
            **extra,
        )

    def room_request(self, offset=0, nights=2, **extra):
        check_in = self.start + timedelta(days=offset)
        return {
            "category": self.category.id,
            "rate_plan": self.plan.id,
            "check_in": check_in,
            "check_out": check_in + timedelta(days=nights),
            "adults": 2,
            **extra,
        }

    def booking(self, offset=0, nights=2, **extra):
        return {
            "rooms": [self.room_request(offset, nights)],
            "guest": {"full_name": "Ana Silva", "email": "ana@example.test"},
            "source": "phone",
            **extra,
        }
