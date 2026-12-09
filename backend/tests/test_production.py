from datetime import timedelta

from django.utils import timezone

from apps.core import idempotency, outbox
from apps.core.errors import DomainError
from apps.core.models import IdempotencyRecord, OutboxEvent


def event(**fields):
    return OutboxEvent.objects.create(
        topic="test", payload={}, **{"next_attempt_at": timezone.now(), **fields}
    )


def test_jobs_health_reports_undelivered_events(db, client):
    assert client.get("/api/v1/health/jobs").status_code == 200
    stuck = event(next_attempt_at=timezone.now() - timedelta(hours=1))
    assert client.get("/api/v1/health/jobs").status_code == 503
    OutboxEvent.objects.filter(pk=stuck.pk).update(attempts=outbox.MAX_ATTEMPTS)
    assert outbox.problems() == {"overdue": 0, "failed": 1}
    assert outbox.retry_failed() == 1
    assert outbox.problems() == {"overdue": 0, "failed": 0}


def test_jobs_health_needs_a_live_scheduler(db, client, settings):
    settings.CELERY_TASK_ALWAYS_EAGER = False
    assert client.get("/api/v1/health/jobs").status_code == 503


def test_purge_keeps_what_is_still_needed(db):
    old = timezone.now() - outbox.KEEP_DELIVERED - timedelta(days=1)
    event(processed_at=old)
    kept = [event(processed_at=timezone.now()), event()]
    for key, expires in (("old", old), ("new", timezone.now() + timedelta(hours=1))):
        IdempotencyRecord.objects.create(scope="s", key=key, request_hash="x", expires_at=expires)
    assert outbox.purge() == 2
    assert set(OutboxEvent.objects.values_list("pk", flat=True)) == {e.pk for e in kept}
    assert list(IdempotencyRecord.objects.values_list("key", flat=True)) == ["new"]


def test_overlong_idempotency_key_is_refused(db):
    try:
        idempotency.run_once("s", "k" * 201, {}, dict)
    except DomainError as error:
        assert error.status == 400
    else:
        raise AssertionError("accepted")
