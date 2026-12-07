import getpass
import os

from django.core.management.base import BaseCommand, CommandError

from apps.accounts import services
from apps.core.errors import DomainError


class Command(BaseCommand):
    help = "Create the hotel, its roles and the first owner account."

    def add_arguments(self, parser):
        parser.add_argument("--email", required=True)
        parser.add_argument("--name", required=True)

    def handle(self, *args, email, name, **options):
        password = os.environ.get("HOTELOS_BOOTSTRAP_PASSWORD") or getpass.getpass(
            "Password (at least 12 characters): "
        )
        try:
            services.bootstrap(email, name, password)
        except DomainError as error:
            raise CommandError(f"{error.detail} {error.errors or ''}") from None
        self.stdout.write(self.style.SUCCESS("Owner account created."))
