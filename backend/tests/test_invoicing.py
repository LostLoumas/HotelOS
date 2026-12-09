"""Fiscal documents: recorded once, never edited, never issued twice."""

import uuid
from decimal import Decimal

import pytest
from django.db import DatabaseError, transaction

from apps.core import outbox
from apps.invoicing import providers, services
from apps.invoicing.models import FiscalDocument, FiscalDocumentLine
from apps.reservations import services as reservations

from .conftest import build_user, client_for
from .factories import World


def deliver():
    while outbox.dispatch():
        pass


@pytest.fixture
def desk(db):
    world = World()
    reservation = reservations.create(world.hotel.id, world.booking(), None)
    folio = reservation.folios.get()
    api = client_for(build_user(world.hotel))
    return world, reservation, folio, api


def configure(api, adapter="manual"):
    response = api.patch("/api/v1/fiscal/provider", {"adapter": adapter}, format="json")
    assert response.status_code == 200, response.data


def post(api, url, data=None):
    return api.post(
        f"/api/v1/{url}", data or {}, format="json", HTTP_IDEMPOTENCY_KEY=str(uuid.uuid4())
    )


def test_manual_invoice_is_recorded_then_frozen(desk):
    world, _, folio, api = desk
    assert post(api, f"folios/{folio.id}/fiscal-documents").data["code"] == (
        "fiscal_not_configured"
    )
    configure(api)
    bad = post(api, f"folios/{folio.id}/fiscal-documents", {"nif": "123456780"})
    assert bad.data["code"] == "nif_invalid"
    created = post(api, f"folios/{folio.id}/fiscal-documents", {"nif": "123456789"})
    assert created.status_code == 201, created.data
    assert created.data["status"] == "draft" and created.data["gross"] == "200.00"
    assert Decimal(created.data["net"]) + Decimal(created.data["tax"]) == Decimal("200.00")
    assert post(api, f"folios/{folio.id}/fiscal-documents").data["code"] == "nothing_to_invoice"

    url = f"fiscal-documents/{created.data['id']}/record"
    done = post(api, url, {"provider_number": "FT 2026/1", "atcud": "ABC-1"})
    assert done.data["status"] == "issued", done.data
    assert post(api, url, {"provider_number": "FT 2026/2"}).data["code"] == "invalid_status"
    document = FiscalDocument.objects.get()
    for change in ({"gross": 1}, {"provider_number": "X"}, {"status": "draft"}):
        with pytest.raises(DatabaseError), transaction.atomic():
            FiscalDocument.objects.filter(pk=document.pk).update(**change)
    with pytest.raises(DatabaseError), transaction.atomic():
        FiscalDocumentLine.objects.all().delete()


def test_correction_is_a_credit_note_then_a_new_invoice(desk):
    world, reservation, folio, api = desk
    configure(api, "fake")
    first = post(api, f"folios/{folio.id}/fiscal-documents")
    deliver()
    first_id = first.data["id"]
    assert FiscalDocument.objects.get(pk=first_id).status == "issued"

    # Cancelling reverses what was invoiced: that needs a credit note first.
    reservations.cancel(world.hotel.id, reservation.id, None)
    blocked = post(api, f"folios/{folio.id}/fiscal-documents")
    assert blocked.data["code"] in ("credit_note_needed", "nothing_to_invoice")

    note = post(api, f"fiscal-documents/{first_id}/credit-note", {"reason": "cancelled"})
    assert note.status_code == 201, note.data
    deliver()
    assert FiscalDocument.objects.get(pk=first_id).status == "credited"
    assert (
        post(api, f"fiscal-documents/{first_id}/credit-note", {"reason": "again"}).data["code"]
        == "invalid_status"
    )
    # Charge and reversal now cancel out.
    assert not services.uninvoiced(folio)

    report = api.get("/api/v1/fiscal/report", {"start": "2026-01-01", "end": "2026-12-31"}).data
    assert [row["currency"] for row in report] == ["EUR"]
    assert all(tax["net"] == "0.00" for tax in report[0]["taxes"])


def test_refused_documents_can_be_retried_and_silence_is_not_resent(desk, monkeypatch):
    _, _, folio, api = desk
    configure(api, "fake")
    sent = []

    def refuse(self, draft, key):
        raise providers.Rejected("bad series")

    monkeypatch.setattr(providers.Fake, "issue", refuse)
    created = post(api, f"folios/{folio.id}/fiscal-documents").data["id"]
    deliver()
    document = FiscalDocument.objects.get(pk=created)
    assert document.status == "failed" and document.error == "bad series"

    def silent(self, draft, key):
        sent.append(key)
        raise providers.NoAnswer

    monkeypatch.setattr(providers.Fake, "issue", silent)
    assert post(api, f"fiscal-documents/{created}/retry").status_code == 200
    deliver()
    assert FiscalDocument.objects.get(pk=created).status == "unknown"
    assert post(api, f"fiscal-documents/{created}/retry").data["code"] == "invalid_status"
    attempts = len(sent)
    monkeypatch.setattr(providers.Fake, "find_by_key", lambda self, key: providers.Issued("FT/9"))
    services.check_unknown()
    document.refresh_from_db()
    assert document.status == "issued" and document.provider_number == "FT/9"
    assert len(sent) == attempts
    assert [s.status for s in document.submissions.all()] == ["failed", "unknown", "issued"]


def test_nif_check_digit():
    assert services.nif_is_valid("123456789") and services.nif_is_valid("500000000")
    assert not services.nif_is_valid("123456788") and not services.nif_is_valid("12345678A")
