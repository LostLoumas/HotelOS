from celery import shared_task
from django.core.cache import cache

from . import outbox

# Written by the scheduled job, read by the health check: proof that beat and a worker are alive.
HEARTBEAT = "jobs-heartbeat"
HEARTBEAT_SECONDS = 5 * 60


@shared_task
def dispatch_outbox() -> int:
    cache.set(HEARTBEAT, 1, HEARTBEAT_SECONDS)
    return outbox.dispatch()


@shared_task
def purge() -> int:
    return outbox.purge()
