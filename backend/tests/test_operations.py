"""A day at the hotel: arrivals, departures, cleaning, maintenance and privacy."""

import uuid
from datetime import timedelta

import pytest

from apps.availability import services as availability
from apps.availability.models import RoomAllocation
from apps.guests.models import Guest, GuestDocument
from apps.housekeeping.models import Task
from apps.privacy import services as privacy
from apps.rooms.models import Room

from .conftest import build_user, client_for
from .factories import World
from .test_reservations import API, create, payload


@pytest.fixture
def world(db):
    world = World()
    world.start = availability.business_date(world.hotel)  # guests arrive today
    return world


def staff(world, role):
    user = build_user(world.hotel, role)
    client = client_for(user)
    client.user = user
    return client


@pytest.fixture
def desk(world):
    return staff(world, "receptionist")


@pytest.fixture
def manager(world):
    return staff(world, "manager")


def book(world, api, **extra):
    response = create(api, payload(world, **extra))
    assert response.status_code == 201, response.data
    return response.data


def act(api, booking, action, **body):
    line = booking["rooms"][0]["id"]
    return api.post(f"{API}/reservation-rooms/{line}/{action}", body, format="json")


def arrive(world, api, **extra):
    response = act(api, book(world, api, **extra), "check-in")
    assert response.status_code == 200, response.data
    return response.data


def pay(api, booking, amount):
    response = api.post(
        f"{API}/folios/{booking['folio_id']}/payments",
        {"amount": amount, "method": "cash"},
        format="json",
        HTTP_IDEMPOTENCY_KEY=str(uuid.uuid4()),
    )
    assert response.status_code == 201, response.data


def room_of(booking):
    return Room.objects.get(pk=booking["rooms"][0]["room_id"])


def test_check_in_records_the_arrival(world, desk):
    data = arrive(world, desk)
    assert data["status"] == "checked_in"
    assert data["rooms"][0]["arrived_at"] and data["rooms"][0]["pinned"]
    today = desk.get(f"{API}/frontdesk/today").data
    assert [x["reference"] for x in today["in_house"]] == [data["reference"]]
    assert today["arrivals"] == [] and today["in_house"][0]["balance"] == "200.00"


def test_arrival_before_the_date_is_refused(world, desk):
    booking = book(world, desk, rooms=[world.room_request(offset=3)])
    assert act(desk, booking, "check-in").data["code"] == "too_early"


def test_an_unready_room_needs_a_manager(world, desk, manager):
    booking = book(world, desk)
    Room.objects.filter(pk=room_of(booking).pk).update(housekeeping_status="dirty")
    assert act(desk, booking, "check-in").data["code"] == "room_not_ready"
    assert act(desk, booking, "check-in", accept_unready=True).status_code == 403
    assert act(manager, booking, "check-in", accept_unready=True).status_code == 200


def test_a_booking_with_a_guest_in_the_house_cannot_be_cancelled_or_moved(world, desk):
    data = arrive(world, desk)
    cancel = desk.post(f"{API}/reservations/{data['id']}/cancel", {}, format="json")
    assert cancel.data["code"] == "invalid_status"
    change = desk.patch(
        f"{API}/reservation-rooms/{data['rooms'][0]['id']}", {"adults": 1}, format="json"
    )
    assert change.data["code"] == "invalid_status"


def test_group_rooms_arrive_separately(world, desk):
    booking = book(world, desk, rooms=[world.room_request(), world.room_request()])
    first = act(desk, booking, "check-in").data
    assert [r["status"] for r in first["rooms"]] == ["checked_in", "confirmed"]
    assert first["status"] == "checked_in"
    second = booking["rooms"][1]["id"]
    assert desk.post(f"{API}/reservation-rooms/{second}/check-in").status_code == 200


def test_check_out_needs_the_bill_settled_and_triggers_cleaning(world, desk):
    data = arrive(world, desk)
    room = room_of(data)
    assert act(desk, data, "check-out").data["code"] == "balance_due"
    pay(desk, data, "200.00")
    gone = act(desk, data, "check-out")
    assert gone.status_code == 200, gone.data
    assert gone.data["status"] == "checked_out" and gone.data["rooms"][0]["departed_at"]
    room.refresh_from_db()
    assert room.housekeeping_status == "dirty"
    assert Task.objects.get(room=room).type == "departure"
    # Left on the day of arrival: nothing keeps the room off sale.
    assert not availability.live(RoomAllocation.objects.filter(room=room)).exists()


def test_a_manager_can_let_a_guest_leave_owing(world, desk, manager):
    data = arrive(world, desk)
    assert act(manager, data, "check-out", allow_balance=True).status_code == 200


def test_the_next_guest_waits_until_the_room_is_empty(world, desk, manager):
    one = World(rooms=1)
    one.start = availability.business_date(one.hotel)
    desk = staff(one, "receptionist")
    stayer = arrive(one, desk)
    later = book(one, desk, rooms=[one.room_request(offset=2)])
    assert later["rooms"][0]["room_id"] == stayer["rooms"][0]["room_id"]
    # Extending into nights someone else holds is refused, and changes nothing.
    wanted = (one.start + timedelta(days=3)).isoformat()
    refused = act(desk, stayer, "extend", check_out=wanted)
    assert refused.data["code"] in ("room_not_free", "no_availability")
    held = RoomAllocation.objects.get(
        reservation_room_id=stayer["rooms"][0]["id"], released_at__isnull=True
    )
    assert held.stay.upper == one.start + timedelta(days=2)


def test_extending_a_stay_adds_only_the_new_nights(world, desk):
    data = arrive(world, desk)
    world.rule("150", priority=5)  # prices went up after the booking
    wanted = (world.start + timedelta(days=3)).isoformat()
    response = act(desk, data, "extend", check_out=wanted)
    assert response.status_code == 200, response.data
    assert response.data["check_out"] == wanted and response.data["total"] == "350.00"
    assert desk.get(f"{API}/folios/{data['folio_id']}").data["balance"] == "350.00"


def test_no_show_keeps_the_agreed_penalty(world, desk):
    booking = book(world, desk)
    data = act(desk, booking, "no-show").data
    assert data["status"] == "no_show"
    assert desk.get(f"{API}/folios/{data['folio_id']}").data["balance"] == "200.00"
    assert not RoomAllocation.objects.filter(released_at__isnull=True).exists()
    assert act(desk, booking, "check-in").data["code"] == "invalid_status"


def test_only_a_manager_waives_a_no_show(world, desk, manager):
    booking = book(world, desk)
    assert act(desk, booking, "no-show", waive_penalty=True).status_code == 403
    data = act(manager, booking, "no-show", waive_penalty=True).data
    assert manager.get(f"{API}/folios/{data['folio_id']}").data["balance"] == "0.00"


# ---- housekeeping and maintenance -----------------------------------------------------------


def test_cleaning_moves_the_room_through_its_statuses(world, desk, manager):
    data = arrive(world, desk)
    pay(desk, data, "200.00")
    act(desk, data, "check-out")
    cleaner, other = staff(world, "housekeeping"), staff(world, "housekeeping")
    task = cleaner.get(f"{API}/housekeeping/tasks").data[0]
    url = f"{API}/housekeeping/tasks/{task['id']}"
    room = room_of(data)

    started = cleaner.post(f"{url}/status", {"status": "in_progress"}, format="json")
    assert started.data["assignee"] == cleaner.user.id
    room.refresh_from_db()
    assert room.housekeeping_status == "cleaning"
    assert other.get(f"{API}/housekeeping/tasks").data == []
    assert other.post(f"{url}/status", {"status": "done"}, format="json").status_code == 403
    assert cleaner.post(f"{url}/status", {"status": "done"}, format="json").status_code == 200

    failed = manager.post(f"{url}/inspection", {"passed": False, "note": "Bin"}, format="json")
    assert failed.data["status"] == "pending"
    cleaner.post(f"{url}/status", {"status": "done"}, format="json")
    assert manager.post(f"{url}/inspection", {"passed": True}, format="json").status_code == 200
    room.refresh_from_db()
    assert room.housekeeping_status == "inspected"


def test_planning_the_day_is_repeatable(world, desk, manager):
    Room.objects.filter(pk=world.rooms[1].pk).update(housekeeping_status="dirty")
    assert manager.post(f"{API}/housekeeping/schedule").data["created"] == 1
    assert manager.post(f"{API}/housekeeping/schedule").data["created"] == 0
    tomorrow = (world.start + timedelta(days=1)).isoformat()
    book(world, desk)
    planned = manager.post(f"{API}/housekeeping/schedule", {"date": tomorrow}, format="json")
    assert planned.data["created"] == 1
    assert Task.objects.filter(type="stayover").count() == 1


def test_the_board_shows_status_without_guest_names(world, desk):
    arrive(world, desk)
    response = staff(world, "housekeeping").get(f"{API}/housekeeping/rooms")
    assert sorted(r["status"] for r in response.data) == ["available", "occupied"]
    assert "Ana" not in response.content.decode()


def test_maintenance_assignment_and_notes(world, manager):
    fixer = staff(world, "maintenance")
    request = fixer.post(
        f"{API}/maintenance/requests",
        {"room": str(world.rooms[0].pk), "title": "Tap", "type": "repair"},
        format="json",
    ).data
    url = f"{API}/maintenance/requests/{request['id']}"
    assigned = manager.patch(url, {"assignee": str(fixer.user.id)}, format="json")
    assert assigned.data["assignee"] == fixer.user.id and assigned.data["status"] == "open"
    outsider = staff(world, "housekeeping")
    refused = manager.patch(url, {"assignee": str(outsider.user.id)}, format="json")
    assert refused.status_code == 404
    assert fixer.post(f"{url}/comments", {"body": "Part ordered"}, format="json").status_code == 201
    listed = fixer.get(f"{API}/maintenance/requests").data[0]
    assert [c["body"] for c in listed["comments"]] == ["Part ordered"]


# ---- guest register and privacy -------------------------------------------------------------


def register(api, data, **fields):
    line = data["rooms"][0]["id"]
    return api.post(f"{API}/reservation-rooms/{line}/guests", fields, format="json")


def add_document(api, guest_id, number="CB123456"):
    return api.post(
        f"{API}/guests/{guest_id}/documents",
        {"type": "passport", "number": number, "issuing_country": "ES"},
        format="json",
    )


def test_documents_are_encrypted_masked_and_audited(world, desk):
    data = arrive(world, desk)
    guest = data["guest"]["id"]
    added = add_document(desk, guest)
    assert added.status_code == 201 and added.data["masked"] == "•••456"
    assert "number" not in added.data
    from django.db import connection

    with connection.cursor() as cursor:
        cursor.execute("SELECT number FROM guests_guestdocument")
        assert "CB123456" not in cursor.fetchone()[0]
    shown = desk.post(f"{API}/guests/{guest}/documents/{added.data['id']}/reveal")
    assert shown.data["number"] == "CB123456"
    from apps.audit.models import AuditLog

    assert AuditLog.objects.filter(action="guest_document.revealed").exists()
    accountant = staff(world, "accountant")
    assert accountant.get(f"{API}/guests/{guest}/documents").status_code == 403


def test_the_register_lists_foreign_guests_and_what_is_missing(world, desk):
    data = arrive(world, desk)
    guest = data["guest"]["id"]
    register(desk, data, guest_id=guest, nationality="ES", full_name="=HYPERLINK(1) Ruiz")
    register(desk, data, full_name="João Costa", nationality="PT")
    add_document(desk, guest)
    response = desk.get(f"{API}/guest-register")
    text = response.content.decode("utf-8-sig")
    assert response["Content-Type"].startswith("text/csv")
    assert "CB123456" in text and "Costa" not in text
    assert "birth_date residence_country" in text
    assert "'=HYPERLINK(1)" in text  # not read as a formula


def privacy_request(api, guest, kind):
    return api.post(f"{API}/data-requests", {"guest": guest, "type": kind}, format="json").data


def test_access_export_holds_what_we_know(world, desk, manager):
    data = arrive(world, desk)
    add_document(desk, data["guest"]["id"])
    found = privacy_request(manager, data["guest"]["id"], "access")
    export = manager.post(f"{API}/data-requests/{found['id']}/export").json()
    assert export["guest"]["email"] == "ana@example.test"
    assert export["identity_documents"][0]["number"] == "CB123456"
    assert export["stays"][0]["reference"] == data["reference"]
    assert export["bookings_made"][0]["bill"][0]["charges"]


def test_erasure_waits_for_the_stay_and_the_bill_then_anonymises(world, desk, manager):
    data = arrive(world, desk)
    guest = data["guest"]["id"]
    add_document(desk, guest)
    found = privacy_request(manager, guest, "erasure")
    url = f"{API}/data-requests/{found['id']}/anonymise"
    assert manager.post(url).data["code"] == "guest_has_stay"
    act(manager, data, "check-out", allow_balance=True)
    assert manager.post(url).data["code"] == "balance_due"
    pay(manager, data, "200.00")
    assert manager.post(url).data["status"] == "done"
    person = Guest.objects.get(pk=guest)
    assert person.full_name == "Anonymised guest" and not person.email and person.anonymised_at
    assert not GuestDocument.objects.exists()
    assert add_document(desk, guest).data["code"] == "anonymised"
    # The money records are untouched.
    assert desk.get(f"{API}/folios/{data['folio_id']}").data["balance"] == "0.00"


def test_documents_are_purged_only_after_the_retention_period(world, desk):
    data = arrive(world, desk)
    add_document(desk, data["guest"]["id"])
    assert privacy.purge_documents() == 0  # no period set: nothing is deleted
    world.hotel.settings.retention_days_documents = 30
    world.hotel.settings.save()
    assert privacy.purge_documents() == 0  # the guest is in the house
    from django.utils import timezone

    from apps.reservations.models import ReservationRoom

    past = world.start - timedelta(days=60)
    ReservationRoom.objects.update(
        status="checked_out", check_in=past, check_out=past + timedelta(days=2)
    )
    GuestDocument.objects.update(created_at=timezone.now() - timedelta(days=60))
    assert privacy.purge_documents() == 1


def test_country_codes_are_stored_in_capitals(hotel):
    from apps.guests.models import Guest

    guest = Guest.objects.create(
        hotel=hotel, full_name="Ana", nationality="es", residence_country="fr"
    )
    assert (guest.nationality, guest.residence_country) == ("ES", "FR")
