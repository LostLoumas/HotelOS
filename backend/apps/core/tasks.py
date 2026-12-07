from celery import shared_task

from . import outbox


@shared_task
def dispatch_outbox() -> int:
    return outbox.dispatch()
