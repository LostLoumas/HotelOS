"""Figures must agree with the bill, one currency at a time."""

import csv
import io
from datetime import timedelta
from decimal import Decimal

import pytest

from apps.availability import services as availability
from apps.payments import services as folios
from apps.payments.models import Folio, FolioCharge

from .conftest import build_user, client_for
from .factories import World
from .test_operations import act, arrive, book, pay, staff
from .test_reservations import API


@pytest.fixture
def world(db):
    world = World(rooms=4)
    world.start = availability.business_date(world.hotel)
    return world


@pytest.fixture
def manager(world):
    return staff(world, "manager")


def period(world, before=0, after=10, **extra):
    return {
        "start": str(world.start - timedelta(days=before)),
        "end": str(world.start + timedelta(days=after)),
        **extra,
    }


def figures(api, path, query):
    response = api.get(f"{API}/analytics/{path}", query)
    assert response.status_code == 200, response.data
    return response.data


def money(world, api, **extra):
    return {row["currency"]: row for row in figures(api, "financial", period(world, **extra))}


def rows(api, world, report):
    response = api.get(f"{API}/analytics/export", period(world, report=report))
    assert response.status_code == 200
    return list(csv.DictReader(io.StringIO(response.content.decode())))


def test_figures_reconcile_with_the_ledger(world, manager):
    paid = arrive(world, manager)
    pay(manager, paid, "200.00")
    partly = book(world, manager)
    pay(manager, partly, "50.00")
    gone = book(world, manager)
    assert (
        manager.post(f"{API}/reservations/{gone['id']}/cancel", {}, format="json").status_code
        == 200
    )

    eur = money(world, manager)["EUR"]
    ledger = FolioCharge.objects.all()
    assert Decimal(eur["charged"]) == sum(c.gross for c in ledger)
    assert Decimal(eur["revenue"]["total"]) + Decimal(eur["tax"]) + Decimal(
        eur["tourist_tax"]
    ) == Decimal(eur["charged"])
    assert eur["received"] == eur["net_received"] == "250.00"
    balance = sum(folios.balance(f) for f in Folio.objects.all())
    assert Decimal(eur["owed"]["total"]) - Decimal(eur["owed"]["credit"]) == balance

    exported = rows(manager, world, "charges")
    assert sum(Decimal(r["gross"]) for r in exported) == Decimal(eur["charged"])
    paid_rows = rows(manager, world, "payments")
    assert sum(Decimal(r["amount"]) for r in paid_rows) == Decimal(eur["net_received"])
    assert {r["status"] for r in rows(manager, world, "reservations")} == {
        "checked_in",
        "confirmed",
        "cancelled",
    }


def test_a_refund_comes_off_the_money_and_back_onto_the_bill(world, manager):
    booking = arrive(world, manager)
    pay(manager, booking, "200.00")
    payment = Folio.objects.get(pk=booking["folio_id"]).payments.get()
    response = manager.post(
        f"{API}/payments/{payment.id}/refunds",
        {"amount": "30.00", "reason": "noise", "reference": "till"},
        format="json",
        HTTP_IDEMPOTENCY_KEY="r1",
    )
    assert response.status_code == 201, response.data
    eur = money(world, manager)["EUR"]
    assert (eur["received"], eur["refunded"], eur["net_received"]) == ("200.00", "30.00", "170.00")
    assert eur["owed"]["in_house"] == "30.00"
    assert [r["amount"] for r in rows(manager, world, "payments")] == ["200.00", "-30.00"]


def test_currencies_are_never_added_together(world, manager):
    book(world, manager)
    folio = Folio.objects.get()
    kwanza = Folio.objects.create(hotel=world.hotel, reservation=folio.reservation, currency="AOA")
    folios.post_penalty(kwanza, None, Decimal("5000.00"), world.start)
    data = money(world, manager)
    assert data["AOA"]["charged"] == "5000.00"
    assert data["EUR"]["charged"] == "200.00"
    assert list(money(world, manager, currency="AOA")) == ["AOA"]


def test_occupancy_rate_and_revenue_per_room(world, manager):
    book(world, manager)  # 2 nights, 200 gross, 6% tax inside
    data = figures(manager, "performance", period(world, after=1))
    assert (data["available_nights"], data["sold_nights"], data["occupancy"]) == (8, 2, "25.0")
    assert data["average_stay"] == "2.0"
    assert data["sources"] == [{"source": "phone", "bookings": 1}]
    eur = data["currencies"][0]
    assert eur["room_revenue"] == "188.68"
    assert (eur["adr"], eur["revpar"]) == ("94.34", "23.59")


def test_a_blocked_room_is_not_counted_as_available(world, manager):
    request = manager.post(
        f"{API}/maintenance/requests",
        {"room": str(world.rooms[0].id), "title": "Leak", "type": "block"},
        format="json",
    ).data
    response = manager.post(
        f"{API}/maintenance/requests/{request['id']}/block",
        {"start": str(world.start), "end": str(world.start + timedelta(days=1))},
        format="json",
    )
    assert response.status_code == 204
    assert figures(manager, "performance", period(world, after=1))["available_nights"] == 7
    today = figures(manager, "operations", {})
    assert (today["rooms"], today["out_of_order"], today["available"]) == (4, 1, 3)


def test_cancellations_and_no_shows(world, manager):
    book(world, manager)
    cancelled = book(world, manager)
    response = manager.post(f"{API}/reservations/{cancelled['id']}/cancel", {}, format="json")
    assert response.status_code == 200, response.data
    assert act(manager, book(world, manager), "no-show").status_code == 200
    data = figures(manager, "performance", period(world))
    assert (data["bookings"], data["cancelled"], data["no_show"]) == (3, 1, 1)
    assert data["cancellation_rate"] == "33.3"
    assert data["sold_nights"] == 2
    assert figures(manager, "activity", period(world))["no_shows"] == 1


def test_today_counts_arrivals_and_occupied_rooms(world, manager):
    arrive(world, manager)
    book(world, manager)
    data = figures(manager, "operations", {})
    assert (data["occupied"], data["available"]) == (1, 2)
    assert (data["arrivals_done"], data["arrivals_expected"]) == (1, 1)
    assert data["occupancy"] == "50.0"


def test_reception_sees_occupancy_but_not_money(world, manager):
    book(world, manager)
    desk = client_for(build_user(world.hotel, "receptionist"))
    assert figures(desk, "performance", period(world))["currencies"] == []
    assert desk.get(f"{API}/analytics/financial", period(world)).status_code == 403
    assert desk.get(f"{API}/analytics/export", period(world, report="charges")).status_code == 403


def test_periods_longer_than_a_year_are_refused(world, manager):
    response = manager.get(f"{API}/analytics/financial", period(world, before=400))
    assert response.status_code == 400
    assert response.json()["code"] == "invalid_dates"
