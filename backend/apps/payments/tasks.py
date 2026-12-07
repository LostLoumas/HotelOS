from celery import shared_task

from . import services


@shared_task
def check_open() -> int:
    return services.check_open()
