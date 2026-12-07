from django.core.management.base import BaseCommand, CommandError

from apps.accounts import services
from apps.accounts.models import User


class Command(BaseCommand):
    help = "Remove two-factor authentication from an account (lost device)."

    def add_arguments(self, parser):
        parser.add_argument("--email", required=True)

    def handle(self, *args, email, **options):
        user = User.objects.filter(email=email.strip().lower()).first()
        if not user:
            raise CommandError("No such account.")
        services.clear_2fa(user)
        self.stdout.write(self.style.SUCCESS("Two-factor authentication removed."))
