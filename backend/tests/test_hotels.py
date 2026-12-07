import pytest
from django.core.management import call_command
from django.db import DatabaseError, connection, transaction

from apps.accounts.models import User
from apps.audit.models import AuditLog
from apps.hotels.models import Hotel
from apps.localization.countries import valid_nif_ao, valid_nif_pt

SETUP = "/api/v1/setup"


@pytest.mark.parametrize(
    ("country", "currency", "timezone", "locales"),
    [
        ("PT", "EUR", "Europe/Lisbon", ["pt-PT", "en"]),
        ("AO", "AOA", "Africa/Luanda", ["pt-AO", "en"]),
    ],
)
def test_setup_applies_country_defaults(owner_api, country, currency, timezone, locales):
    assert owner_api.get("/api/v1/setup/status").data == {"configured": False}
    response = owner_api.post(SETUP, {"country_code": country, "name": "Casa"}, format="json")
    assert response.status_code == 201
    assert (response.data["default_currency"], response.data["timezone"]) == (currency, timezone)
    assert owner_api.get("/api/v1/hotel/settings").data["enabled_locales"] == locales
    again = owner_api.post(SETUP, {"country_code": country, "name": "Casa"}, format="json")
    assert again.data["code"] == "already_configured"


@pytest.mark.parametrize(
    ("value", "valid"),
    [("501442600", True), ("123456789", True), ("123456780", False), ("12345678", False)],
)
def test_portuguese_nif_check_digit(value, valid):
    assert valid_nif_pt(value) is valid


@pytest.mark.parametrize(
    ("value", "valid"),
    [("5417000000", True), ("004567891LA042", True), ("12345", False)],
)
def test_angolan_nif_format(value, valid):
    assert valid_nif_ao(value) is valid


def test_setup_rejects_a_bad_nif_and_timezone(owner_api):
    bad = {"country_code": "PT", "name": "Casa", "nif": "123456780"}
    assert owner_api.post(SETUP, bad, format="json").data["errors"] == {"nif": ["invalid_tax_id"]}
    bad = {"country_code": "PT", "name": "Casa", "timezone": "Mars/Base"}
    assert "timezone" in owner_api.post(SETUP, bad, format="json").data["errors"]
    assert not Hotel.objects.get().is_configured


def test_changes_are_audited_and_country_locks_after_go_live(hotel, owner_api):
    owner_api.post(SETUP, {"country_code": "PT", "name": "Casa"}, format="json")
    owner_api.patch("/api/v1/hotel", {"default_currency": "AOA"}, format="json")
    entry = AuditLog.objects.get(action="hotel.updated")
    assert entry.changes == {"default_currency": {"from": "EUR", "to": "AOA"}}

    moved = owner_api.patch("/api/v1/hotel", {"country_code": "AO"}, format="json")
    assert moved.data["timezone"] == "Africa/Luanda"
    Hotel.objects.update(status="live")
    locked = owner_api.patch("/api/v1/hotel", {"country_code": "PT"}, format="json")
    assert locked.data["code"] == "country_locked"


def test_default_locale_cannot_be_disabled(owner_api):
    owner_api.post(SETUP, {"country_code": "PT", "name": "Casa"}, format="json")
    response = owner_api.patch("/api/v1/hotel/settings", {"enabled_locales": ["en"]}, format="json")
    assert response.status_code == 400


def test_public_hotel_exposes_no_private_fields(client, owner_api):
    assert client.get("/api/v1/public/hotel").status_code == 404
    owner_api.post(
        SETUP,
        {"country_code": "PT", "name": "Casa", "legal_name": "Casa Lda", "nif": "501442600"},
        format="json",
    )
    data = client.get("/api/v1/public/hotel").json()
    assert data["name"] == "Casa" and data["enabled_locales"] == ["pt-PT", "en"]
    assert not {"nif", "legal_name", "id"} & data.keys()


def test_exchange_rates_are_immutable_decimals(owner_api):
    data = {
        "base": "EUR",
        "quote": "AOA",
        "rate": "1062.12345678",
        "effective_at": "2026-12-01T00:00:00Z",
        "source": "Manual",
    }
    response = owner_api.post("/api/v1/exchange-rates", data, format="json")
    assert response.status_code == 201 and response.data["rate"] == "1062.12345678"
    with pytest.raises(DatabaseError, match="immutable"), transaction.atomic():
        with connection.cursor() as cursor:
            cursor.execute("UPDATE hotels_exchangerate SET rate = 1")
    assert (
        owner_api.post("/api/v1/exchange-rates", {**data, "rate": "0"}, format="json").status_code
        == 400
    )


def test_bootstrap_command_creates_the_first_owner(db, monkeypatch):
    monkeypatch.setenv("HOTELOS_BOOTSTRAP_PASSWORD", "a-long-first-passphrase")
    call_command("bootstrap", email="Boss@Example.test", name="Boss")
    user = User.objects.get(email="boss@example.test")
    assert user.membership.role.code == "owner" and user.must_set_up_2fa
    assert Hotel.objects.count() == 1
    with pytest.raises(Exception, match="already"):
        call_command("bootstrap", email="x@example.test", name="X")
