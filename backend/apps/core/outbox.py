import logging
from collections.abc import Callable
from datetime import timedelta

from django.db import transaction
from django.utils import timezone

from .models import OutboxEvent

logger = logging.getLogger(__name__)
MAX_ATTEMPTS = 8
_handlers: dict[str, Callable[[dict], None]] = {}


def handler(topic: str):
    def register(function):
        _handlers[topic] = function
        return function

    return register


def publish(topic: str, payload: dict) -> OutboxEvent:
    """Record an event. Payloads must not contain secrets: they are stored in clear."""
    event = OutboxEvent.objects.create(topic=topic, payload=payload, next_attempt_at=timezone.now())
    from .tasks import dispatch_outbox

    transaction.on_commit(dispatch_outbox.delay, robust=True)
    return event


def dispatch(limit: int = 50) -> int:
    delivered = 0
    with transaction.atomic():
        events = list(
            OutboxEvent.objects.select_for_update(skip_locked=True)
            .filter(
                processed_at__isnull=True,
                attempts__lt=MAX_ATTEMPTS,
                next_attempt_at__lte=timezone.now(),
            )
            .order_by("next_attempt_at")[:limit]
        )
        for event in events:
            event.attempts += 1
            try:
                with transaction.atomic():
                    _handlers[event.topic](event.payload)
            except Exception as error:  # one failing event must not block the others
                logger.exception("Outbox event %s failed", event.id)
                event.last_error = type(error).__name__
                event.next_attempt_at = timezone.now() + timedelta(seconds=30 * 2**event.attempts)
            else:
                event.processed_at = timezone.now()
                delivered += 1
            event.save()
    return delivered
