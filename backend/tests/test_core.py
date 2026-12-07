from concurrent.futures import ThreadPoolExecutor
from decimal import Decimal

import pytest
from django.db import DatabaseError, connection, transaction

from apps.audit import services as audit
from apps.audit.models import AuditLog
from apps.core import crypto, idempotency, outbox
from apps.core.errors import DomainError
from apps.core.ids import uuid7
from apps.core.models import OutboxEvent
from apps.core.money import CurrencyMismatch, Money


def test_money_rejects_floats_and_mixed_currencies():
    with pytest.raises(TypeError):
        Money(1.5, "EUR")
    with pytest.raises(TypeError):
        Money(Decimal("1"), "EUR") * 1.1
    with pytest.raises(CurrencyMismatch):
        Money(Decimal("1"), "EUR") + Money(Decimal("1"), "AOA")
    with pytest.raises(ValueError):
        Money(Decimal("1"), "USD")


def test_money_rounds_half_up():
    assert Money(Decimal("2.005"), "EUR").as_dict() == {"amount": "2.01", "currency": "EUR"}


def test_uuid7_is_time_ordered_and_versioned():
    first, second = uuid7(), uuid7()
    assert first.version == 7
    assert first.int >> 80 <= second.int >> 80


def test_encryption_roundtrip_and_key_rotation(settings):
    old = crypto.encrypt("secret")
    assert "secret" not in old
    settings.FIELD_ENCRYPTION_KEYS = [
        "new:bmV3LWtleS0zMi1ieXRlcy1sb25nLWZvci10ZXN0cyE=",
        *settings.FIELD_ENCRYPTION_KEYS,
    ]
    assert crypto.decrypt(old) == "secret"
    assert crypto.encrypt("secret").startswith("new:")


@pytest.mark.parametrize(
    "sql", ["UPDATE audit_auditlog SET action='x'", "DELETE FROM audit_auditlog"]
)
def test_audit_log_cannot_be_altered(db, sql):
    audit.record("something.happened")
    with pytest.raises(DatabaseError, match="append-only"), transaction.atomic():
        with connection.cursor() as cursor:
            cursor.execute(sql)
    assert AuditLog.objects.get().action == "something.happened"


def test_audit_redacts_sensitive_values(db):
    entry = audit.record(
        "x", changes={"password": "p", "nested": {"api_token": "t"}, "name": "Ana"}
    )
    assert entry.changes == {
        "password": "[redacted]",
        "nested": {"api_token": "[redacted]"},
        "name": "Ana",
    }


def test_outbox_retries_a_failed_event_without_blocking_others(db):
    seen = []

    @outbox.handler("test.ok")
    def ok(payload):
        seen.append(payload["n"])

    @outbox.handler("test.fail")
    def fail(payload):
        raise RuntimeError("boom")

    outbox.publish("test.fail", {})
    outbox.publish("test.ok", {"n": 1})
    assert outbox.dispatch() == 1
    failed = OutboxEvent.objects.get(topic="test.fail")
    assert seen == [1]
    assert failed.processed_at is None and failed.attempts == 1
    assert outbox.dispatch() == 0  # backed off


def test_idempotency_replays_and_rejects_a_changed_request(db):
    calls = []

    def action():
        calls.append(1)
        return {"id": len(calls)}

    assert idempotency.run_once("s", "k", {"a": 1}, action) == {"id": 1}
    assert idempotency.run_once("s", "k", {"a": 1}, action) == {"id": 1}
    assert calls == [1]
    with pytest.raises(DomainError) as error:
        idempotency.run_once("s", "k", {"a": 2}, action)
    assert error.value.code == "idempotency_key_reused"


@pytest.mark.django_db(transaction=True)
def test_idempotency_runs_once_under_concurrency():
    calls = []

    def attempt(_):
        try:
            return idempotency.run_once("s", "race", {}, lambda: calls.append(1) or {"ok": True})
        finally:
            connection.close()

    with ThreadPoolExecutor(max_workers=8) as pool:
        results = list(pool.map(attempt, range(16)))
    assert calls == [1]
    assert results == [{"ok": True}] * 16
