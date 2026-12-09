"""Money: nothing is paid twice, confirmed twice, mixed between currencies or lost."""

import hashlib
import hmac
import json
import threading
import time
import uuid
from datetime import timedelta
from decimal import Decimal
from types import SimpleNamespace

import pytest
from django.core import mail
from django.db import DatabaseError, connections, transaction
from django.utils import timezone
from rest_framework.test import APIClient

from apps.availability.models import RoomAllocation
from apps.core import outbox
from apps.core.errors import DomainError
from apps.core.money import Money
from apps.payments import services as payments
from apps.payments.models import Folio, Payment, ProviderAccount, WebhookEvent
from apps.payments.providers.base import BadSignature, Intent
from apps.payments.providers.fake import SIGNATURE_HEADER, sign
from apps.payments.providers.stripe_checkout import StripeProvider
from apps.pricing.models import DepositPolicy
from apps.reservations import billing, services
from apps.reservations.models import Reservation

from .conftest import build_user, client_for
from .test_online_booking import API, open_world, reserve, with_token


def connect(world, methods=("card", "mb_way", "multibanco")):
    return payments.save_account(
        world.hotel, "fake", {"method_types": list(methods), "is_active": True}, None
    )


def deliver():
    while outbox.dispatch():
        pass


@pytest.fixture
def world(db):
    world = open_world()
    connect(world)
    return world


def key():
    return str(uuid.uuid4())


def book_online(world, method="card"):
    response = reserve(APIClient(), world, method=method)
    assert response.status_code == 201, response.data
    assert response.data["status"] == "awaiting_payment"
    return response.data["reference"], with_token(response.data["token"])


def pay(guest, reference, method="card", request_key=None):
    return guest.post(
        f"{API}/bookings/{reference}/payments",
        {"method": method, "locale": "en"},
        format="json",
        HTTP_IDEMPOTENCY_KEY=request_key or key(),
    )


def gateway(payment_id, outcome):
    response = APIClient().post(
        f"{API}/fake-payments/{payment_id}", {"outcome": outcome}, format="json"
    )
    assert response.status_code == 204, response.data
    deliver()


def of(reference) -> Reservation:
    return Reservation.objects.get(reference=reference)


def folio_of(reference) -> Folio:
    return Folio.objects.get(reservation__reference=reference)


def test_online_payment_confirms_the_booking(world):
    reference, guest = book_online(world)
    assert of(reference).payment_due_at < timezone.now() + timedelta(minutes=61)
    request_key = key()
    started = pay(guest, reference, request_key=request_key)
    assert started.status_code == 201, started.data
    assert started.data["amount"] == "200.00" and started.data["instructions"]["type"] == "redirect"
    # The return address carries no booking token: the gateway would see it.
    assert "token" not in started.data["instructions"]["url"]
    assert pay(guest, reference, request_key=request_key).data["id"] == started.data["id"]
    assert Payment.objects.count() == 1
    assert of(reference).status == "awaiting_payment"

    deliver()  # the "payment needed" email
    mail.outbox.clear()
    gateway(started.data["id"], "paid")
    assert of(reference).status == "confirmed"
    assert payments.balance(folio_of(reference)) == 0
    assert payments.payment_status(folio_of(reference)) == "paid"
    subjects = sorted(m.subject for m in mail.outbox)
    assert subjects == [f"Booking {reference} confirmed", f"Payment received: booking {reference}"]
    assert "not an invoice" in "".join(m.body for m in mail.outbox)
    seen = guest.get(f"{API}/bookings/{reference}").data
    assert seen["paid"] == "200.00" and seen["due_now"] == "0.00" and not seen["pay_methods"]
    assert guest.get(f"{API}/payments/{started.data['id']}/status").data["status"] == "paid"


def test_another_guest_cannot_see_or_pay(world):
    reference, guest = book_online(world)
    payment = pay(guest, reference).data["id"]
    _, stranger = book_online(world)
    assert pay(stranger, reference).status_code == 404
    assert stranger.get(f"{API}/payments/{payment}/status").status_code == 404


def test_deposit_is_enough_to_confirm_and_the_rest_stays_due(world):
    world.plan.deposit_policy = DepositPolicy.objects.create(
        hotel=world.hotel, name={"en": "Half"}, type="percent", value=Decimal(50)
    )
    world.plan.save()
    reference, guest = book_online(world)
    started = pay(guest, reference).data
    assert started["amount"] == "100.00"
    assert Payment.objects.get().purpose == "deposit"
    gateway(started["id"], "paid")
    assert of(reference).status == "confirmed"
    assert payments.balance(folio_of(reference)) == Decimal("100.00")
    assert payments.payment_status(folio_of(reference)) == "partially_paid"
    assert guest.get(f"{API}/bookings/{reference}").data["due_now"] == "100.00"


def test_failed_payment_is_reported_and_can_be_retried(world):
    reference, guest = book_online(world)
    first = pay(guest, reference).data
    deliver()  # the "payment needed" email
    mail.outbox.clear()
    gateway(first["id"], "failed")
    assert of(reference).status == "awaiting_payment"
    assert [m.subject for m in mail.outbox] == [f"Payment not completed: booking {reference}"]
    second = pay(guest, reference).data
    gateway(second["id"], "paid")
    assert of(reference).status == "confirmed"


def test_starting_again_closes_the_unfinished_attempt(world):
    reference, guest = book_online(world)
    first = pay(guest, reference).data
    second = pay(guest, reference, "mb_way").data
    assert Payment.objects.get(pk=first["id"]).status == "expired"
    assert second["instructions"]["type"] == "wait_for_phone_approval"


def test_multibanco_keeps_the_room_for_the_voucher(world):
    reference, guest = book_online(world, "multibanco")
    started = pay(guest, reference, "multibanco")
    assert started.status_code == 201, started.data
    due = of(reference).payment_due_at
    assert due > timezone.now() + timedelta(days=7)
    assert RoomAllocation.objects.get(released_at__isnull=True).expires_at == due
    gateway(started.data["id"], "processing")
    assert pay(guest, reference, "card").data["code"] == "payment_in_progress"


def _expire(reference):
    past = timezone.now() - timedelta(minutes=1)
    Reservation.objects.filter(reference=reference).update(payment_due_at=past)
    services.expire_unpaid()
    deliver()


def test_money_after_the_deadline_rebooks_when_the_room_is_still_free(world):
    reference, guest = book_online(world)
    started = pay(guest, reference).data
    _expire(reference)
    assert of(reference).status == "cancelled"
    gateway(started["id"], "paid")
    assert of(reference).status == "confirmed"
    assert payments.balance(folio_of(reference)) == 0


def test_money_after_the_room_was_sold_is_flagged_not_confirmed(db):
    world = open_world(rooms=1)
    connect(world)
    reference, guest = book_online(world)
    started = pay(guest, reference).data
    # The gateway cannot be stopped any more, then the booking runs out of time.
    Payment.objects.filter(pk=started["id"]).update(instructions={"fake_outcome": "processing"})
    _expire(reference)
    assert reserve(APIClient(), world).status_code == 201
    gateway(started["id"], "paid")
    assert of(reference).status == "cancelled"
    assert Payment.objects.get(pk=started["id"]).attention == "late_payment_no_room"


def test_callbacks_must_be_signed_and_count_once(world):
    reference, guest = book_online(world)
    payment = Payment.objects.get(pk=pay(guest, reference).data["id"])
    account = payment.provider_account
    Payment.objects.filter(pk=payment.pk).update(instructions={"fake_outcome": "paid"})
    body = json.dumps(
        {"id": "evt_1", "type": "payment.paid", "kind": "payment", "ref": payment.provider_ref}
    )
    url = f"/api/v1/webhooks/payments/fake/{account.id}"
    secret = json.loads(account.credentials)["webhook_secret"]

    def send(signature):
        return APIClient().post(
            url,
            body,
            content_type="application/json",
            **{"HTTP_" + SIGNATURE_HEADER.upper().replace("-", "_"): signature},
        )

    forged = send(sign("guess", body.encode()))
    assert forged.status_code == 400 and forged.data["code"] == "bad_signature"
    assert not WebhookEvent.objects.exists()
    assert send(sign(secret, body.encode())).status_code == 200
    assert send(sign(secret, body.encode())).status_code == 200
    deliver()
    assert WebhookEvent.objects.count() == 1
    assert of(reference).status == "confirmed"
    assert Payment.objects.get(pk=payment.pk).status == "paid"


def test_status_never_goes_back_and_wrong_amounts_are_not_applied(world):
    reference, guest = book_online(world)
    payment = Payment.objects.get(pk=pay(guest, reference).data["id"])
    Payment.objects.filter(pk=payment.pk).update(
        instructions={"fake_outcome": "paid", "fake_amount": "1.00"}
    )
    payments.refresh(payment)
    payment.refresh_from_db()
    assert payment.status == "pending" and payment.attention == "amount_mismatch"
    gateway_status = SimpleNamespace(status="paid", amount=Money("200", "EUR"))
    payments.apply_status(payment.pk, gateway_status)
    payments.apply_status(payment.pk, SimpleNamespace(status="failed", amount=None))
    assert Payment.objects.get(pk=payment.pk).status == "paid"


def test_cancelling_closes_open_online_payments(world):
    reference, guest = book_online(world)
    started = pay(guest, reference).data
    reservation = of(reference)
    services.cancel(world.hotel.id, reservation.id, None)
    deliver()
    assert Payment.objects.get(pk=started["id"]).status == "expired"


# ---- staff ----------------------------------------------------------------------------------


@pytest.fixture
def desk(world):
    reservation = services.create(world.hotel.id, world.booking(), None)
    folio = reservation.folios.get()
    owner = build_user(world.hotel)
    return SimpleNamespace(
        world=world, reservation=reservation, folio=folio, owner=owner, api=client_for(owner)
    )


def take(api, folio, amount, method="cash", request_key=None, **extra):
    return api.post(
        f"/api/v1/folios/{folio.id}/payments",
        {"amount": amount, "method": method, **extra},
        format="json",
        HTTP_IDEMPOTENCY_KEY=request_key or key(),
    )


def refund(api, payment_id, amount, request_key=None, reference="till 12", **extra):
    return api.post(
        f"/api/v1/payments/{payment_id}/refunds",
        {"amount": amount, "reason": "goodwill", "reference": reference, **extra},
        format="json",
        HTTP_IDEMPOTENCY_KEY=request_key or key(),
    )


def test_cash_transfers_and_never_more_than_is_due(desk):
    cash = take(desk.api, desk.folio, "80.00")
    assert cash.status_code == 201 and cash.data["status"] == "paid", cash.data
    assert take(desk.api, desk.folio, "120.01").data["code"] == "amount_exceeds_due"
    transfer = take(desk.api, desk.folio, "120.00", "bank_transfer")
    assert transfer.data["status"] == "pending"
    # Money on its way counts, so it cannot be collected twice.
    assert take(desk.api, desk.folio, "0.01").data["code"] == "amount_exceeds_due"
    assert payments.balance(desk.folio) == Decimal("120.00")
    done = desk.api.post(
        f"/api/v1/payments/{transfer.data['id']}/confirm-offline",
        {"received": True, "reference": "TRF 99"},
        format="json",
    )
    assert done.data["status"] == "paid" and done.data["reference"] == "TRF 99"
    folio = desk.api.get(f"/api/v1/folios/{desk.folio.id}").data
    assert folio["balance"] == "0.00" and folio["payment_status"] == "paid"


def test_refunds_are_capped_idempotent_and_documented(desk):
    payment = take(desk.api, desk.folio, "200.00").data["id"]
    assert refund(desk.api, payment, "50", reference="").data["code"] == "reference_required"
    request_key = key()
    first = refund(desk.api, payment, "50.00", request_key)
    assert first.status_code == 201 and first.data["status"] == "partially_refunded"
    assert refund(desk.api, payment, "50.00", request_key).data["refunds"] == first.data["refunds"]
    assert refund(desk.api, payment, "150.01").data["code"] == "amount_exceeds_paid"
    assert refund(desk.api, payment, "150.00").data["status"] == "refunded"
    assert payments.balance(desk.folio) == Decimal("200.00")
    assert payments.payment_status(desk.folio) == "refunded"


def test_large_refunds_need_a_second_person(desk):
    saved = desk.api.patch(
        "/api/v1/payment-settings",
        {"refund_approval_above": {"EUR": "100"}},
        format="json",
    )
    assert saved.status_code == 200, saved.data
    payment = take(desk.api, desk.folio, "200.00").data["id"]
    small = refund(desk.api, payment, "60.00")
    assert small.data["refunds"][0]["status"] == "succeeded"
    # Splitting does not get round the limit.
    large = refund(desk.api, payment, "60.00").data["refunds"][0]
    assert large["status"] == "requested"
    url = f"/api/v1/refunds/{large['id']}/approve"
    own = desk.api.post(url, {"approve": True}, format="json")
    assert own.data["code"] == "second_person_required"
    manager = client_for(build_user(desk.world.hotel, "manager"))
    approved = manager.post(url, {"approve": True}, format="json")
    assert approved.data["status"] == "succeeded", approved.data
    assert payments.refunded(desk.folio) == Decimal("120.00")


def test_extras_are_added_and_reversed_not_edited(desk):
    from apps.services.models import Service
    from apps.taxation.models import TaxCategory

    minibar = Service.objects.create(
        hotel=desk.world.hotel,
        code="minibar",
        kind="other",
        name={"en": "Minibar", "pt-PT": "Minibar"},
        price=Decimal("5.30"),
        currency="EUR",
        price_basis="per_unit",
        tax_category=TaxCategory.objects.get(hotel=desk.world.hotel, code="accommodation"),
    )
    added = desk.api.post(
        f"/api/v1/folios/{desk.folio.id}/charges",
        {"service": str(minibar.id), "quantity": 2},
        format="json",
    )
    assert added.status_code == 201, added.data
    assert added.data["balance"] == "210.60"
    charge = next(c for c in added.data["charges"] if c["type"] == "service")
    url = f"/api/v1/folio-charges/{charge['id']}/reverse"
    assert desk.api.post(url, {"reason": "mistake"}, format="json").status_code == 201
    again = desk.api.post(url, {"reason": "mistake"}, format="json")
    assert again.data["code"] == "already_reversed"
    assert payments.balance(desk.folio) == Decimal("200.00")


def test_the_database_protects_money_rows(desk):
    payment = Payment.objects.get(pk=take(desk.api, desk.folio, "10.00").data["id"])
    with pytest.raises(DatabaseError), transaction.atomic():
        Payment.objects.filter(pk=payment.pk).delete()
    with pytest.raises(DatabaseError), transaction.atomic():
        Payment.objects.filter(pk=payment.pk).update(currency="AOA")
        connections["default"].check_constraints()


@pytest.mark.django_db(transaction=True)
def test_two_people_cannot_collect_the_same_balance():
    world = open_world()
    reservation = services.create(world.hotel.id, world.booking(), None)
    folio = reservation.folios.get()
    results = []

    def collect():
        try:
            billing.take_payment(
                world.hotel.id,
                folio.id,
                {"amount": Decimal("200.00"), "method": "cash"},
                key(),
                None,
            )
            results.append("paid")
        except DomainError as error:
            results.append(error.code)
        finally:
            connections.close_all()

    threads = [threading.Thread(target=collect) for _ in range(3)]
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join()
    assert sorted(results) == ["amount_exceeds_due", "amount_exceeds_due", "paid"]


# ---- providers ------------------------------------------------------------------------------


def test_provider_keys_are_write_only_and_checked(desk):
    url = "/api/v1/payment-providers/stripe"
    body = {
        "method_types": ["card"],
        "mode": "sandbox",
        "is_active": True,
        "credentials": {"secret_key": "sk_live_x", "webhook_secret": "whsec_x"},
    }
    ProviderAccount.objects.all().delete()
    wrong = desk.api.patch(url, body, format="json")
    assert wrong.data["code"] == "credentials_invalid"
    body["credentials"]["secret_key"] = "sk_test_abc123"
    saved = desk.api.patch(url, body, format="json")
    assert saved.status_code == 200, saved.data
    listed = desk.api.get("/api/v1/payment-providers").data
    assert "sk_test_abc123" not in json.dumps(listed, default=str)
    stripe_row = next(p for p in listed if p["provider"] == "stripe")
    assert stripe_row["configured_fields"] == ["secret_key", "webhook_secret"]
    with connections["default"].cursor() as cursor:
        cursor.execute("SELECT credentials FROM payments_provideraccount")
        assert "sk_test" not in cursor.fetchone()[0]
    taken = desk.api.patch(
        "/api/v1/payment-providers/fake",
        {"method_types": ["card"], "is_active": True},
        format="json",
    )
    assert taken.data["code"] == "method_taken"


def test_angola_has_no_stripe(db):
    world = open_world(country="AO", currency="AOA")
    with pytest.raises(DomainError, match="country"):
        payments.save_account(world.hotel, "stripe", {}, None)


def stripe_adapter(**session):
    adapter = StripeProvider(None, {"secret_key": "sk_test_x", "webhook_secret": "whsec_test"})
    calls = []

    def record(*args):
        calls.append(args)
        return SimpleNamespace(**session)

    sessions = SimpleNamespace(create=record, retrieve=record, expire=record)
    client = SimpleNamespace(v1=SimpleNamespace(checkout=SimpleNamespace(sessions=sessions)))
    return adapter, client, calls


def test_stripe_checkout_request(monkeypatch):
    adapter, client, calls = stripe_adapter(id="cs_test_1", url="https://checkout.test/1")
    monkeypatch.setattr(StripeProvider, "client", client)
    action = adapter.create_payment(
        Intent("p1", Money("123.45", "EUR"), "mb_way", "Casa", "pt-PT", "https://a", "https://b")
    )
    params, options = calls[0]
    assert params["allowed_payment_method_types"] == ["mb_way"]
    assert params["line_items"][0]["price_data"]["unit_amount"] == 12345
    assert params["locale"] == "pt" and "customer_email" not in params
    assert options == {"idempotency_key": "payment-p1"}
    assert action.provider_ref == "cs_test_1" and action.type == "redirect"


@pytest.mark.parametrize(
    "session,expected",
    [
        (("open", "unpaid", None), "pending"),
        (("complete", "paid", "succeeded"), "paid"),
        (("complete", "unpaid", "requires_action"), "processing"),
        (("complete", "unpaid", "requires_payment_method"), "failed"),
        (("expired", "unpaid", None), "expired"),
    ],
)
def test_stripe_status(monkeypatch, session, expected):
    status, payment_status, intent = session
    adapter, client, _ = stripe_adapter(
        status=status,
        payment_status=payment_status,
        amount_total=20000,
        currency="eur",
        payment_intent=intent and SimpleNamespace(status=intent),
    )
    monkeypatch.setattr(StripeProvider, "client", client)
    result = adapter.fetch_status("cs_test_1")
    assert result.status == expected and result.amount == Money("200", "EUR")


def test_stripe_webhook_signature():
    adapter, _, _ = stripe_adapter()
    body = json.dumps(
        {
            "id": "evt_1",
            "object": "event",
            "type": "checkout.session.completed",
            "data": {"object": {"id": "cs_test_1", "object": "checkout.session"}},
        }
    ).encode()

    def header(secret, at):
        digest = hmac.new(secret.encode(), f"{at}.".encode() + body, hashlib.sha256)
        return {"Stripe-Signature": f"t={at},v1={digest.hexdigest()}"}

    event = adapter.verify_webhook(header("whsec_test", int(time.time())), body)
    assert (event.kind, event.object_ref) == ("payment", "cs_test_1")
    for bad in (
        header("whsec_wrong", int(time.time())),
        header("whsec_test", int(time.time()) - 3600),
        {},
    ):
        with pytest.raises(BadSignature):
            adapter.verify_webhook(bad, body)


# ---- reconciliation -------------------------------------------------------------------------


def test_reconciliation_matches_and_lists_exceptions(desk):
    one = take(desk.api, desk.folio, "100.00", "tpa", reference="SLIP-1").data["id"]
    two = take(desk.api, desk.folio, "40.00", "tpa", reference="SLIP-2").data["id"]
    three = take(desk.api, desk.folio, "60.00", "tpa").data["id"]
    imported = desk.api.post(
        "/api/v1/reconciliations",
        {
            "currency": "EUR",
            "label": "Bank, week 1",
            "csv": "Reference;Amount;Fee\nSLIP-1;100,00;0,50\nSLIP-2;41,00;0\nNOPE;60,00;0\n",
        },
        format="json",
    )
    assert imported.status_code == 201, imported.data
    lines = {line["external_ref"]: line for line in imported.data["lines"]}
    assert lines["SLIP-1"]["status"] == "matched" and str(lines["SLIP-1"]["payment"]) == one
    assert lines["SLIP-2"]["status"] == "mismatch"
    assert lines["NOPE"]["status"] == "unmatched"
    assert imported.data["fees"] == "0.50"
    assert {p["id"] for p in imported.data["unsettled"]} == {two, three}
    url = f"/api/v1/reconciliations/{imported.data['id']}/match"
    wrong = desk.api.post(url, {"line": lines["NOPE"]["id"], "payment": two}, format="json")
    assert wrong.data["code"] == "match_invalid"
    paired = desk.api.post(url, {"line": lines["NOPE"]["id"], "payment": three}, format="json")
    assert paired.data["matched"] == 2, paired.data
    bad = desk.api.post(
        "/api/v1/reconciliations",
        {"currency": "EUR", "label": "x", "csv": "reference,amount\nA,abc\n"},
        format="json",
    )
    assert bad.data["code"] == "statement_invalid"
