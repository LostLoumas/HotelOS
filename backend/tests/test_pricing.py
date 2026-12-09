"""Quotes checked against figures worked out by hand."""

from datetime import date, timedelta
from decimal import Decimal

import pytest

from apps.core.errors import DomainError
from apps.hotels.models import Hotel
from apps.pricing import engine
from apps.pricing.models import DepositPolicy, LengthDiscount, OccupancyFee, Promotion
from apps.services.models import Service
from apps.taxation.models import TaxCategory, TouristTaxRule

from .factories import World


def quote(world, nights=3, **extra):
    stay = engine.StayRequest(
        category=world.category,
        rate_plan=world.plan,
        check_in=world.start,
        check_out=world.start + timedelta(days=nights),
        adults=extra.pop("adults", 2),
        **extra,
    )
    return engine.price(world.hotel, stay, date.today())


def code_of(function):
    with pytest.raises(DomainError) as error:
        function()
    return error.value.code


def tourist(world, **extra):
    values = {"basis": "person_night", "amount": Decimal("2"), "currency": "EUR", **extra}
    return TouristTaxRule.objects.create(
        hotel=world.hotel, jurisdiction=world.city, valid_from=date(2020, 1, 1), **values
    )


def test_worked_example_with_every_component(db):
    # Thursday to Sunday: 100, then 130 for Friday and Saturday, less 10% for 3 nights.
    world = World()
    world.rule("130", weekdays=[5, 6], priority=1)
    OccupancyFee.objects.create(
        hotel=world.hotel, rate_plan=world.plan, guest_type="child", age_to=11, amount=15
    )
    LengthDiscount.objects.create(hotel=world.hotel, rate_plan=world.plan, min_nights=3, percent=10)
    world.plan.deposit_policy = DepositPolicy.objects.create(
        hotel=world.hotel, name={"en": "30%"}, type="percent", value=30
    )
    world.plan.save()
    world.tax("food", "13")
    breakfast = Service.objects.create(
        hotel=world.hotel,
        code="breakfast",
        kind="breakfast",
        name={"en": "Breakfast"},
        price=10,
        currency="EUR",
        price_basis="per_person_night",
        tax_category=TaxCategory.objects.get(hotel=world.hotel, code="food"),
    )
    tourist(world, min_age=13, max_nights=7)

    result = quote(world, children_ages=(8,), services=((breakfast.id, 1),))

    lines = [
        (line["type"], line["quantity"], line["net"], line["tax"], line["gross"])
        for line in result["lines"]
    ]
    assert lines == [
        ("room", 1, "84.91", "5.09", "90.00"),
        ("extra_guest", 1, "14.15", "0.85", "15.00"),
        ("room", 1, "110.38", "6.62", "117.00"),
        ("extra_guest", 1, "14.15", "0.85", "15.00"),
        ("room", 1, "110.38", "6.62", "117.00"),
        ("extra_guest", 1, "14.15", "0.85", "15.00"),
        ("service", 9, "79.65", "10.35", "90.00"),
        ("tourist_tax", 2, "4.00", "0.00", "4.00"),
        ("tourist_tax", 2, "4.00", "0.00", "4.00"),
        ("tourist_tax", 2, "4.00", "0.00", "4.00"),
    ]
    assert (result["net"], result["tax"], result["total"]) == ("439.77", "31.23", "471.00")
    assert result["deposit"]["amount"] == "137.70"  # 30% of 459.00, tourist tax excluded
    assert result["unverified_tax"] is True
    # 50% of the 369.00 accommodation inside seven days; all of it inside two.
    assert engine.cancellation_penalty(result, world.start - timedelta(7)) == Decimal("0.00")
    assert engine.cancellation_penalty(result, world.start - timedelta(6)) == Decimal("184.50")
    assert engine.cancellation_penalty(result, world.start - timedelta(1)) == Decimal("369.00")


def test_tax_added_on_top_for_exclusive_prices(db):
    world = World(country="AO", currency="AOA", inclusive=False, rate="7")
    world.plan.rules.all().update(nightly_price=Decimal("50000"))
    result = quote(world, nights=2)
    assert (result["net"], result["tax"], result["total"]) == (
        "100000.00",
        "7000.00",
        "107000.00",
    )
    assert result["currency"] == "AOA"


def test_fixed_promotion_is_shared_to_the_cent(db):
    world = World()
    Promotion.objects.create(
        hotel=world.hotel, code="SAVE10", discount_type="fixed", value=10, currency="EUR"
    )
    result = quote(world, promo_code="save10")
    assert [line["gross"] for line in result["lines"]] == ["96.67", "96.67", "96.66"]
    assert result["total"] == "290.00"
    assert code_of(lambda: quote(world, promo_code="nope")) == "promotion_invalid"


def test_missing_tax_rate_blocks_the_sale(db):
    world = World()
    world.accommodation.delete()
    assert code_of(lambda: quote(world)) == "tax_rate_missing"


def test_rate_changes_on_its_effective_date(db):
    world = World()
    world.accommodation.valid_to = world.start
    world.accommodation.save()
    later = {"valid_from": world.start + timedelta(1)}
    world.tax("accommodation", "10", **later)
    result = quote(world, nights=2)
    assert [line["tax_rate"] for line in result["lines"]] == ["6.0000", "10.0000"]


def test_municipal_rate_wins_over_national(db):
    world = World()
    world.tax("accommodation", "4", jurisdiction=world.city)
    assert quote(world, nights=1)["lines"][0]["tax_rate"] == "4.0000"


def test_live_hotel_uses_verified_rates_only(db):
    world = World()
    Hotel.objects.filter(pk=world.hotel.pk).update(status="live")
    world.hotel.refresh_from_db()
    assert code_of(lambda: quote(world)) == "tax_rate_missing"


@pytest.mark.parametrize(
    ("rule", "adults", "ages", "expected"),
    [
        ({"max_nights": 2}, 2, (), "8.00"),  # two of three nights
        ({"min_age": 13}, 1, (12, 13), "12.00"),  # the 12-year-old is exempt
        ({"basis": "room_night"}, 2, (), "6.00"),
        ({"basis": "percent", "amount": Decimal("5")}, 2, (), "14.16"),  # 5% of 94.34
        ({"months": []}, 2, (), "12.00"),
    ],
)
def test_tourist_tax_rules(db, rule, adults, ages, expected):
    world = World()
    tourist(world, **rule)
    result = quote(world, adults=adults, children_ages=ages)
    total = sum(Decimal(line["gross"]) for line in result["lines"] if line["type"] == "tourist_tax")
    assert total == Decimal(expected)


def test_limits(db):
    world = World()
    assert code_of(lambda: quote(world, adults=4)) == "occupancy_exceeded"
    assert code_of(lambda: quote(world, nights=0)) == "invalid_dates"
    world.plan.min_stay = 4
    assert code_of(lambda: quote(world)) == "stay_length"
    world.plan.min_stay = 1
    world.plan.rules.update(end_date=world.start)
    assert code_of(lambda: quote(world)) == "rate_unavailable"


def test_money_never_becomes_a_float(db):
    result = quote(World())
    for line in result["lines"]:
        assert all(isinstance(line[key], str) for key in ("unit_price", "net", "tax", "gross"))
