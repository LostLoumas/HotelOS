from celery import shared_task

from . import services


@shared_task
def purge_documents() -> int:
    return services.purge_documents()
