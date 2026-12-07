import io
import uuid
from datetime import timedelta

import pytest
from django.db import DatabaseError, connection, transaction
from django.utils import timezone
from PIL import Image

from apps.payments.models import FolioCharge
from apps.reservations.models import Reservation

from .conftest import build_hotel, build_user, client_for
from .factories import World

API = "/api/v1"


@pytest.fixture
def world(db):
    return World()


@pytest.fixture
def desk(world):
    return client_for(build_user(world.hotel, "receptionist", two_factor=False))


@pytest.fixture
def manager(world):
    return client_for(build_user(world.hotel, "manager"))


def payload(world, **extra):
    data = world.booking(**extra)
    for room in data["rooms"]:
        for key in ("category", "rate_plan"):
            room[key] = str(room[key])
        for key in ("check_in", "check_out"):
            room[key] = room[key].isoformat()
    return data


def create(api, data, key=None):
    return api.post(
        f"{API}/reservations", data, format="json", HTTP_IDEMPOTENCY_KEY=key or str(uuid.uuid4())
    )


def balance(api, reservation):
    return api.get(f"{API}/folios/{reservation['folio_id']}").data["balance"]


def test_booking_is_priced_assigned_and_billed(world, desk):
    response = create(desk, payload(world))
    assert response.status_code == 201, response.data
    data = response.data
    assert data["reference"].startswith("HOS-") and data["status"] == "confirmed"
    assert data["total"] == "200.00" and data["rooms"][0]["room_number"] in ("101", "102")
    assert balance(desk, data) == "200.00"


def test_retry_with_the_same_key_books_once(world, desk):
    data = payload(world)
    first, second = create(desk, data, "k1"), create(desk, data, "k1")
    assert first.data["id"] == second.data["id"]
    assert Reservation.objects.count() == 1
    assert desk.post(f"{API}/reservations", data, format="json").data["code"] == (
        "idempotency_key_required"
    )


def test_a_stale_price_is_refused(world, desk):
    response = create(desk, payload(world, expected_total="150.00"))
    assert response.status_code == 409 and response.data["code"] == "price_changed"


def test_past_arrival_is_refused(world, desk):
    data = payload(world)
    data["rooms"][0]["check_in"] = "2020-01-01"
    assert create(desk, data).data["code"] == "invalid_dates"


def test_history_keeps_its_price_when_rates_change(world, desk):
    reservation = create(desk, payload(world)).data
    world.plan.rules.update(nightly_price=999)
    again = desk.get(f"{API}/reservations/{reservation['id']}").data
    assert again["total"] == "200.00"


def test_modification_reprices_into_a_new_snapshot(world, desk):
    reservation = create(desk, payload(world)).data
    line = reservation["rooms"][0]
    longer = (world.start + timedelta(3)).isoformat()
    url = f"{API}/reservation-rooms/{line['id']}"
    changed = desk.patch(
        url, {"check_out": longer, "version": reservation["version"]}, format="json"
    )
    assert changed.status_code == 200, changed.data
    assert changed.data["total"] == "300.00"
    assert changed.data["rooms"][0]["room_number"] == line["room_number"]
    assert balance(desk, changed.data) == "300.00"
    stale = desk.patch(url, {"adults": 1, "version": reservation["version"]}, format="json")
    assert stale.data["code"] == "stale"


def test_failed_modification_changes_nothing(world, desk):
    first = create(desk, payload(world)).data
    create(desk, payload(world))
    third = create(desk, payload(world, offset=2)).data
    url = f"{API}/reservation-rooms/{third['rooms'][0]['id']}"
    response = desk.patch(url, {"check_in": world.start.isoformat()}, format="json")
    assert response.data["code"] == "no_availability"
    after = desk.get(f"{API}/reservations/{third['id']}").data
    assert after["rooms"] == third["rooms"]
    assert balance(desk, first) == "200.00"


def test_penalty_applies_and_only_a_manager_waives_it(world, desk, manager):
    world.start = world.start.__class__.today() + timedelta(3)  # inside the 7-day tier
    reservation = create(desk, payload(world)).data
    url = f"{API}/reservations/{reservation['id']}/cancel"
    assert reservation["cancellation_penalty"] == "100.00"
    assert desk.post(url, {"waive_penalty": True}, format="json").status_code == 403
    cancelled = desk.post(url, {"reason": "Flight"}, format="json").data
    assert cancelled["status"] == "cancelled" and balance(desk, cancelled) == "100.00"
    assert desk.post(url, {}, format="json").data["code"] == "invalid_status"

    second = create(desk, payload(world)).data
    waived = manager.post(
        f"{API}/reservations/{second['id']}/cancel", {"waive_penalty": True}, format="json"
    ).data
    assert balance(desk, waived) == "0.00"


def test_assigning_a_room_pins_it_and_moves_others(world, desk):
    first = create(desk, payload(world)).data
    second = create(desk, payload(world)).data
    target = next(r for r in world.rooms if r.number == second["rooms"][0]["room_number"])
    url = f"{API}/reservation-rooms/{first['rooms'][0]['id']}/assign"
    assigned = desk.post(url, {"room": str(target.id)}, format="json")
    assert assigned.status_code == 200, assigned.data
    assert assigned.data["rooms"][0]["pinned"] is True
    other = desk.get(f"{API}/reservations/{second['id']}").data["rooms"][0]
    assert other["room_number"] != target.number
    back = f"{API}/reservation-rooms/{second['rooms'][0]['id']}/assign"
    refused = desk.post(back, {"room": str(target.id)}, format="json")
    assert refused.data["code"] == "room_not_free"


def test_snapshots_and_charges_cannot_be_altered(world, desk):
    create(desk, payload(world))
    for table in ("pricing_pricesnapshot", "payments_foliocharge"):
        with pytest.raises(DatabaseError, match="immutable"), transaction.atomic():
            with connection.cursor() as cursor:
                cursor.execute(f"DELETE FROM {table}")


def test_a_charge_cannot_change_currency_from_its_folio(world, desk):
    create(desk, payload(world))
    charge = FolioCharge.objects.first()
    charge.pk, charge.currency = uuid.uuid4(), "AOA"
    with pytest.raises(DatabaseError, match="charge_in_folio_currency"), transaction.atomic():
        charge.save(force_insert=True)
        with connection.cursor() as cursor:
            cursor.execute("SET CONSTRAINTS ALL IMMEDIATE")


def test_availability_search_and_calendar(world, desk):
    create(desk, payload(world))
    end = world.start + timedelta(2)
    found = desk.get(
        f"{API}/availability?check_in={world.start}&check_out={end}&adults=2&children_ages=4"
    ).data
    assert found[0]["available"] == 1 and found[0]["offers"][0]["total"] == "200.00"
    calendar = desk.get(f"{API}/calendar?start={world.start}&days=7").data
    assert len(calendar["rooms"]) == 2 and len(calendar["entries"]) == 1
    assert "Ana Silva" in calendar["entries"][0]["label"]


def test_confirming_a_pending_payment(world, desk):
    due = (timezone.now() + timedelta(days=2)).isoformat()
    reservation = create(desk, payload(world, status="awaiting_payment", payment_due_at=due)).data
    # The bill exists for deposits, with nothing charged yet.
    assert reservation["outstanding"] == reservation["total"]
    confirmed = desk.post(f"{API}/reservations/{reservation['id']}/confirm", {}, format="json")
    assert confirmed.data["status"] == "confirmed" and balance(desk, confirmed.data) == "200.00"


def test_search_and_isolation_between_hotels(world, desk):
    reservation = create(desk, payload(world)).data
    assert desk.get(f"{API}/reservations?q=silva").data["results"][0]["id"] == reservation["id"]
    assert desk.get(f"{API}/guests?q=ana@").data["results"][0]["full_name"] == "Ana Silva"
    stranger = client_for(build_user(build_hotel(), "owner"))
    assert stranger.get(f"{API}/reservations/{reservation['id']}").status_code == 404
    assert stranger.get(f"{API}/folios/{reservation['folio_id']}").status_code == 404
    assert stranger.get(f"{API}/room-categories").data == []
    # Another hotel's category cannot be referenced either.
    response = stranger.post(
        f"{API}/rooms", {"number": "9", "category": str(world.category.id)}, format="json"
    )
    assert response.status_code == 400


def test_configuration_guards(world, manager):
    reservation = create(manager, payload(world)).data
    room = next(r for r in world.rooms if r.number == reservation["rooms"][0]["room_number"])
    response = manager.patch(
        f"{API}/rooms/{room.id}", {"service_state": "out_of_service"}, format="json"
    )
    assert response.data["code"] == "room_has_bookings"
    assert manager.delete(f"{API}/room-categories/{world.category.id}").data["code"] == "in_use"
    duplicate = {"number": "101", "category": str(world.category.id)}
    assert manager.post(f"{API}/rooms", duplicate, format="json").status_code in (400, 409)
    ambiguous = {
        "rate_plan": str(world.plan.id),
        "category": str(world.category.id),
        "kind": "seasonal",
        "nightly_price": "80",
        "start_date": world.start.isoformat(),
    }
    response = manager.post(f"{API}/rate-rules", ambiguous, format="json")
    assert response.data["errors"] == {"priority": ["ambiguous_rule"]}


def test_verified_tax_rates_are_locked_and_cannot_overlap(world):
    api = client_for(build_user(world.hotel, "accountant"))
    url = f"{API}/tax/rates/{world.accommodation.id}"
    assert api.post(f"{url}/verify").data["verified"] is True
    assert api.patch(url, {"rate": "9"}, format="json").data["code"] == "verified_locked"
    assert api.delete(url).data["code"] == "verified_locked"
    overlap = {
        "jurisdiction": str(world.national.id),
        "category": str(world.accommodation.category_id),
        "tax_code": "X",
        "rate": "9",
        "valid_from": world.start.isoformat(),
    }
    assert api.post(f"{API}/tax/rates", overlap, format="json").data["code"] == "conflict"
    end = {"valid_to": (world.start - timedelta(1)).isoformat()}
    assert api.patch(url, end, format="json").status_code == 200
    assert api.post(f"{API}/tax/rates", overlap, format="json").status_code == 201


def test_photos_are_reencoded_and_other_files_refused(world, manager, settings, tmp_path):
    settings.MEDIA_ROOT = tmp_path
    url = f"{API}/room-categories/{world.category.id}/photos"
    buffer = io.BytesIO()
    Image.new("RGB", (4000, 1000), "red").save(buffer, "JPEG")
    buffer.seek(0)
    buffer.name = "room.jpg"
    created = manager.post(url, {"image": buffer}, format="multipart")
    assert created.status_code == 201, created.data
    assert created.data["url"].endswith(".webp")
    stored = next(tmp_path.rglob("*.webp"))
    assert Image.open(stored).size == (2400, 600)
    fake = io.BytesIO(b"<script>alert(1)</script>")
    fake.name = "x.jpg"
    assert manager.post(url, {"image": fake}, format="multipart").data["code"] == "photo_format"
    assert manager.delete(f"{API}/photos/{created.data['id']}").status_code == 204
    assert not stored.exists()
