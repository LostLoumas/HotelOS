from celery import shared_task

from . import services


@shared_task
def check_unknown() -> int:
    return services.check_unknown()
