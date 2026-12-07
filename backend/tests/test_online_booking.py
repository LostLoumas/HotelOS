"""The public booking path: what a stranger can and cannot do."""

import re
import threading
import uuid
from datetime import timedelta
from decimal import Decimal

import pytest
from django.core import mail
from django.db import connections
from django.utils import timezone
from rest_framework.test import APIClient

from apps.availability.models import Hold, RoomAllocation
from apps.core import outbox
from apps.hotels.models import Hotel
from apps.reservations.models import Reservation
from apps.services.models import Service
from apps.taxation.models import TaxCategory, TaxRate
from apps.website import services as website
from apps.website.models import SiteContent

from .conftest import build_user, client_for
from .factories import World

API = "/api/v1/public"


def open_world(**kwargs) -> World:
    world = World(**kwargs)
    world.category.is_published = True
    world.category.save()
    TaxRate.objects.filter(hotel=world.hotel).update(verified_at=timezone.now())
    Hotel.objects.filter(pk=world.hotel.pk).update(status="live", email="desk@casa.test")
    SiteContent.objects.update_or_create(
        hotel=world.hotel,
        defaults={
            "pay_at_hotel": True,
            "bank_transfer": True,
            "bank_details": "IBAN TEST 0000",
            "transfer_days": 3,
        },
    )
    world.hotel = Hotel.objects.select_related("settings").get(pk=world.hotel.pk)
    return world


@pytest.fixture
def world(db):
    return open_world()


def rooms_for(world, count=1, **extra):
    room = world.room_request(**extra)
    for key in ("category", "rate_plan"):
        room[key] = str(room[key])
    for key in ("check_in", "check_out"):
        room[key] = room[key].isoformat()
    return [room] * count


def quote(api, rooms, **extra):
    return api.post(f"{API}/quotes", {"rooms": rooms, **extra}, format="json")


def hold(api, quote_id):
    return api.post(f"{API}/holds", {"quote": quote_id}, format="json")


def book(api, token, quote_id, key=None, method="at_hotel", email="rui@example.test", **extra):
    data = {
        "hold": token,
        "quote": quote_id,
        "guest": {"full_name": "Rui Costa", "email": email, "phone": "+351900000000"},
        "payment_method": method,
        "locale": "en",
        "accept_terms": True,
        **extra,
    }
    return api.post(
        f"{API}/bookings", data, format="json", HTTP_IDEMPOTENCY_KEY=key or str(uuid.uuid4())
    )


def reserve(api, world, count=1, method="at_hotel", **extra):
    priced = quote(api, rooms_for(world, count, **extra))
    assert priced.status_code == 201, priced.data
    held = hold(api, priced.data["id"])
    assert held.status_code == 201, held.data
    return book(api, held.data["token"], priced.data["id"], method=method)


def with_token(token) -> APIClient:
    client = APIClient()
    client.credentials(HTTP_X_BOOKING_TOKEN=token)
    return client


def deliver():
    outbox.dispatch()


def test_guest_books_without_an_account_and_is_emailed(world):
    api = APIClient()
    search = api.get(
        f"{API}/availability",
        {"check_in": world.start, "check_out": world.start + timedelta(days=2), "adults": 2},
    )
    assert search.status_code == 200, search.data
    assert search.data[0]["left"] == 2 and search.data[0]["offers"][0]["total"] == "200.00"

    response = reserve(api, world)
    assert response.status_code == 201, response.data
    data = response.data
    assert data["status"] == "confirmed" and data["total"] == "200.00"
    reservation = Reservation.objects.get(reference=data["reference"])
    assert reservation.source == "website" and reservation.created_by is None
    assert reservation.terms_accepted_at and reservation.locale == "en"
    assert Hold.objects.get().status == "converted"
    assert RoomAllocation.objects.filter(released_at__isnull=True).count() == 1

    deliver()
    assert [m.subject for m in mail.outbox] == [f"Booking {data['reference']} confirmed"]
    token = re.search(r"#token=(\S+)", mail.outbox[0].body).group(1)
    seen = with_token(token).get(f"{API}/bookings/{data['reference']}")
    assert seen.status_code == 200 and seen.data["guest_name"] == "Rui Costa"


def test_confirmation_is_written_in_portuguese(world):
    api = APIClient()
    priced = quote(api, rooms_for(world))
    token = hold(api, priced.data["id"]).data["token"]
    assert book(api, token, priced.data["id"], locale="pt-PT").status_code == 201
    deliver()
    assert mail.outbox[0].subject.endswith("confirmada")
    assert "200,00 EUR" in mail.outbox[0].body and "/pt-PT/booking/manage" in mail.outbox[0].body


def test_bank_transfer_waits_for_payment(world):
    response = reserve(APIClient(), world, method="bank_transfer")
    assert response.data["status"] == "awaiting_payment"
    assert response.data["bank_details"] == "IBAN TEST 0000" and response.data["payment_due_at"]
    deliver()
    assert "IBAN TEST 0000" in mail.outbox[0].body


def test_deposit_rates_cannot_be_paid_at_the_hotel(world):
    from apps.pricing.models import DepositPolicy

    world.plan.deposit_policy = DepositPolicy.objects.create(
        hotel=world.hotel, name={"en": "Half"}, type="percent", value=Decimal(50)
    )
    world.plan.save()
    api = APIClient()
    priced = quote(api, rooms_for(world))
    assert priced.data["payment_methods"] == ["bank_transfer"]
    token = hold(api, priced.data["id"]).data["token"]
    assert book(api, token, priced.data["id"]).data["code"] == "payment_method"
    # The refusal rolled everything back: the rooms are still held.
    assert book(api, token, priced.data["id"], method="bank_transfer").status_code == 201


def test_a_hold_keeps_others_out_and_can_be_released(db):
    world = open_world(rooms=1)
    api = APIClient()
    first = quote(api, rooms_for(world))
    second = quote(api, rooms_for(world))
    token = hold(api, first.data["id"]).data["token"]
    assert hold(api, second.data["id"]).data["code"] == "no_availability"
    assert api.delete(f"{API}/holds/{token}").status_code == 204
    assert book(api, token, first.data["id"]).data["code"] == "hold_expired"
    assert hold(api, second.data["id"]).status_code == 201


def test_expired_hold_cannot_book(world):
    api = APIClient()
    priced = quote(api, rooms_for(world))
    token = hold(api, priced.data["id"]).data["token"]
    past = timezone.now() - timedelta(minutes=1)
    Hold.objects.update(expires_at=past)
    RoomAllocation.objects.update(expires_at=past)
    assert book(api, token, priced.data["id"]).data["code"] == "hold_expired"
    assert not Reservation.objects.exists()


def test_hold_only_books_what_it_holds(world):
    api = APIClient()
    one = quote(api, rooms_for(world))
    two = quote(api, rooms_for(world, count=2))
    token = hold(api, one.data["id"]).data["token"]
    assert book(api, token, two.data["id"]).data["code"] == "hold_expired"


def test_price_change_between_quote_and_booking_is_not_accepted_silently(world):
    api = APIClient()
    priced = quote(api, rooms_for(world))
    token = hold(api, priced.data["id"]).data["token"]
    world.plan.rules.update(nightly_price=Decimal(150))
    assert book(api, token, priced.data["id"]).data["code"] == "price_changed"
    assert not Reservation.objects.exists()


def test_repeating_a_booking_request_creates_one_booking(world):
    api = APIClient()
    priced = quote(api, rooms_for(world))
    token = hold(api, priced.data["id"]).data["token"]
    key = str(uuid.uuid4())
    first = book(api, token, priced.data["id"], key=key)
    again = book(api, token, priced.data["id"], key=key)
    assert first.data["reference"] == again.data["reference"]
    assert Reservation.objects.count() == 1


def test_private_things_cannot_be_bought_online(world):
    api = APIClient()
    hidden = Service.objects.create(
        hotel=world.hotel,
        code="staff",
        kind="other",
        name={"en": "Staff only"},
        price=Decimal(1),
        currency="EUR",
        price_basis="per_stay",
        tax_category=TaxCategory.objects.get(hotel=world.hotel, code="accommodation"),
    )
    extra = rooms_for(world, services=[{"service": str(hidden.id), "quantity": 1}])
    assert quote(api, extra).data["code"] == "service_unavailable"
    world.plan.is_public = False
    world.plan.save()
    assert quote(api, rooms_for(world)).data["code"] == "rate_unavailable"
    world.plan.is_public, world.category.is_published = True, False
    world.plan.save()
    world.category.save()
    assert quote(api, rooms_for(world)).data["code"] == "rate_unavailable"
    assert api.get(f"{API}/room-categories").data == []


def test_the_browser_cannot_claim_a_tourist_tax_exemption(world):
    from datetime import date

    from apps.taxation.models import TouristTaxRule

    TouristTaxRule.objects.create(
        hotel=world.hotel,
        jurisdiction=world.city,
        basis="person_night",
        amount=Decimal(2),
        currency="EUR",
        valid_from=date(2020, 1, 1),
        verified_at=timezone.now(),
    )
    priced = quote(APIClient(), rooms_for(world, tourist_exempt=2))
    assert priced.data["total"] == "208.00"


def test_booking_is_closed_until_the_hotel_goes_live(db):
    world = World()
    api = APIClient()
    assert quote(api, rooms_for(world)).data["code"] == "booking_closed"
    search = api.get(
        f"{API}/availability",
        {"check_in": world.start, "check_out": world.start + timedelta(days=1)},
    )
    assert search.data["code"] == "booking_closed"


def test_go_live_needs_the_whole_checklist(db):
    world = World()
    owner = client_for(build_user(world.hotel))
    state = owner.get("/api/v1/website/go-live").data
    assert not state["live"]
    assert {i["code"] for i in state["items"] if not i["ok"]} >= {
        "tax",
        "payment",
        "legal",
        "fiscal",
    }
    refused = owner.post("/api/v1/website/go-live", {"live": True}, format="json")
    assert refused.data["code"] == "not_ready"

    world.category.is_published = True
    world.category.save()
    TaxRate.objects.filter(hotel=world.hotel).update(verified_at=timezone.now())
    Hotel.objects.filter(pk=world.hotel.pk).update(email="desk@casa.test")
    text = {"pt-PT": "Texto", "en": "Text"}
    saved = owner.patch(
        "/api/v1/website",
        {"pay_at_hotel": True, "privacy_policy": text, "terms": text},
        format="json",
    )
    assert saved.status_code == 200, saved.data
    invoicing = owner.patch("/api/v1/fiscal/provider", {"adapter": "manual"}, format="json")
    assert invoicing.status_code == 200, invoicing.data
    hotel = Hotel.objects.select_related("settings").get(pk=world.hotel.pk)
    assert all(i["ok"] for i in website.checklist(hotel)), website.checklist(hotel)
    assert owner.post("/api/v1/website/go-live", {"live": True}, format="json").data["live"]


def test_public_site_never_shows_bank_details(world):
    response = APIClient().get(f"{API}/site")
    assert response.status_code == 200 and "IBAN" not in str(response.data)


def test_links_reveal_nothing_about_who_has_booked(world):
    api = APIClient()
    reserve(api, world)
    deliver()
    mail.outbox.clear()
    known = api.post(
        f"{API}/booking-links", {"email": "rui@example.test", "locale": "en"}, format="json"
    )
    unknown = api.post(
        f"{API}/booking-links", {"email": "nobody@example.test", "locale": "en"}, format="json"
    )
    assert known.status_code == unknown.status_code == 202
    deliver()
    assert [m.to for m in mail.outbox] == [["rui@example.test"]]
    token = re.search(r"#token=(\S+)", mail.outbox[0].body).group(1)
    assert len(with_token(token).get(f"{API}/bookings").data) == 1
    # Asking again and again does not flood the mailbox.
    for _ in range(5):
        api.post(
            f"{API}/booking-links", {"email": "rui@example.test", "locale": "en"}, format="json"
        )
    deliver()
    assert len(mail.outbox) == 3


def test_a_link_only_opens_its_own_booking(world):
    api = APIClient()
    mine = reserve(api, world)
    theirs = reserve(api, world)
    client = with_token(mine.data["token"])
    assert client.get(f"{API}/bookings/{theirs.data['reference']}").status_code == 404
    assert with_token("forged").get(f"{API}/bookings").data["code"] == "link_invalid"
    assert APIClient().get(f"{API}/bookings").data["code"] == "link_invalid"


def test_guest_cancels_after_seeing_the_fee(world):
    api = APIClient()
    made = reserve(api, world)
    client = with_token(made.data["token"])
    url = f"{API}/bookings/{made.data['reference']}/cancel"
    stale = client.post(url, {"expected_penalty": "99.00"}, format="json")
    assert stale.data["code"] == "price_changed"
    done = client.post(url, {"expected_penalty": "0.00"}, format="json")
    assert done.status_code == 200 and done.data["status"] == "cancelled"
    assert not RoomAllocation.objects.filter(released_at__isnull=True).exists()
    deliver()
    # The confirmation is out of date by now, so only the cancellation is sent.
    assert [m.subject for m in mail.outbox] == [f"Booking {made.data['reference']} cancelled"]


def test_calendar_shows_free_nights_and_prices(db):
    world = open_world(rooms=1)
    api = APIClient()
    reserve(api, world)
    days = api.get(f"{API}/room-categories/double/calendar", {"start": world.start, "days": 3}).data
    assert [d["available"] for d in days] == [False, False, True]
    assert days[0]["price"] == "100.00"
    detail = api.get(f"{API}/room-categories/double").data
    assert detail["from_price"] == {"amount": "100.00", "currency": "EUR"}


@pytest.mark.django_db(transaction=True)
def test_many_visitors_cannot_hold_the_same_room():
    world = open_world(rooms=1)
    quotes = [quote(APIClient(), rooms_for(world)).data["id"] for _ in range(6)]
    results = []

    def attempt(quote_id):
        try:
            results.append(hold(APIClient(), quote_id).status_code)
        finally:
            connections.close_all()

    threads = [threading.Thread(target=attempt, args=(q,)) for q in quotes]
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join()
    assert sorted(results) == [201] + [409] * 5


def test_cancellation_email_states_the_fee(db):
    world = open_world()
    api = APIClient()
    soon = (timezone.localdate() + timedelta(days=2) - world.start).days
    made = reserve(api, world, offset=soon)
    assert made.status_code == 201, made.data
    fee = with_token(made.data["token"]).get(f"{API}/bookings").data[0]["cancellation_penalty"]
    assert fee == "100.00"
    url = f"{API}/bookings/{made.data['reference']}/cancel"
    with_token(made.data["token"]).post(url, {"expected_penalty": fee}, format="json")
    deliver()
    assert "Cancellation fee: EUR 100.00" in mail.outbox[-1].body
