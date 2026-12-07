from celery import shared_task
from django.db import transaction

from . import services


@shared_task
def release_expired() -> int:
    with transaction.atomic():
        return services.release_expired()
