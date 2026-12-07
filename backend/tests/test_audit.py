"""Reading the audit log."""

from datetime import UTC, datetime
from unittest import mock

from apps.audit import services as audit
from apps.hotels.models import Hotel

from .conftest import build_user, client_for

URL = "/api/v1/audit-logs"


def actions(response) -> list[str]:
    assert response.status_code == 200, response.content
    return [row["action"] for row in response.json()["results"]]


def test_filters_by_area_and_person(hotel, owner, owner_api):
    for action in ("payment.created", "room.updated", "auth.login", "guest_document.revealed"):
        audit.record(action, actor=owner, hotel_id=hotel.id)
    audit.record("payment_provider.saved", hotel_id=hotel.id)
    audit.record("payment.created", hotel_id=None)  # another hotel's, or nobody's

    assert actions(owner_api.get(URL, {"area": "money"})) == [
        "payment_provider.saved",
        "payment.created",
    ]
    assert actions(owner_api.get(URL, {"area": "setup"})) == ["room.updated"]
    assert actions(owner_api.get(URL, {"area": "access"})) == ["auth.login"]
    mine = actions(owner_api.get(URL, {"actor": owner.id}))
    assert "payment_provider.saved" not in mine
    assert len(mine) == 4
    assert owner_api.get(URL, {"actor": "nobody"}).status_code == 400
    assert owner_api.get(URL, {"date_from": "soon"}).status_code == 400


def test_dates_follow_the_hotel_calendar(hotel, owner_api):
    Hotel.objects.filter(pk=hotel.pk).update(timezone="Europe/Lisbon")
    # 23:30 UTC on 30 June is already 1 July in Lisbon. The log cannot be rewritten
    # afterwards, so the entry is written with the clock set back.
    with mock.patch(
        "django.utils.timezone.now", return_value=datetime(2020, 6, 30, 23, 30, tzinfo=UTC)
    ):
        audit.record("room.deleted", hotel_id=hotel.id)
    audit.record("room.updated", hotel_id=hotel.id)

    july = owner_api.get(URL, {"date_from": "2020-07-01", "date_to": "2020-07-01"})
    assert actions(july) == ["room.deleted"]
    assert actions(owner_api.get(URL, {"date_to": "2020-06-30"})) == []


def test_details_follow_what_the_role_may_read(hotel, owner_api):
    for action in ("guest.updated", "payment.created", "room.updated"):
        audit.record(action, hotel_id=hotel.id, changes={"note": "private"})
    admin = client_for(build_user(hotel, "system_admin"))

    rows = {row["action"]: row for row in admin.get(URL).json()["results"]}
    assert rows["guest.updated"]["changes"] == {}
    assert rows["guest.updated"]["changes_hidden"] is True
    assert rows["payment.created"]["changes_hidden"] is True
    assert rows["room.updated"]["changes"] == {"note": "private"}
    for row in owner_api.get(URL).json()["results"]:
        assert row["changes"] == {"note": "private"}
        assert row["changes_hidden"] is False


def test_only_permitted_roles_read_it(hotel):
    assert client_for(build_user(hotel, "receptionist")).get(URL).status_code == 403


def test_the_log_never_keeps_what_was_typed_about_a_guest(owner_api):
    typed = {"full_name": "Ana Sousa", "email": "ana@example.com", "phone": "+351911111111"}
    created = owner_api.post("/api/v1/guests", typed, format="json")
    assert created.status_code == 201, created.content
    url = f"/api/v1/guests/{created.json()['id']}"
    # The whole form comes back with one field edited.
    edited = owner_api.patch(url, {**typed, "phone": "+351922222222"}, format="json")
    assert edited.status_code == 200, edited.content

    rows = owner_api.get(URL, {"area": "guests"}).json()["results"]
    assert [row["changes"] for row in rows] == [
        {"fields": ["phone"]},
        {"fields": ["email", "full_name", "phone"]},
    ]
