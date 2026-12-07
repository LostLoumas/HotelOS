from django.core.management.base import BaseCommand

from apps.core import outbox


class Command(BaseCommand):
    help = "Show undelivered background events, and optionally try the failed ones again."

    def add_arguments(self, parser):
        parser.add_argument("--retry", action="store_true")

    def handle(self, *args, retry, **options):
        for name, count in outbox.problems().items():
            self.stdout.write(f"{name}: {count}")
        if retry:
            self.stdout.write(f"queued again: {outbox.retry_failed()}")
