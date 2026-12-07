from django.conf import settings
from django.db import models

from apps.core.money import CURRENCY_CHOICES
from apps.rooms.models import HotelOwned


class Folio(HotelOwned):
    """A bill in one currency."""

    reservation = models.ForeignKey(
        "reservations.Reservation", on_delete=models.PROTECT, related_name="folios"
    )
    currency = models.CharField(max_length=3, choices=CURRENCY_CHOICES)
    status = models.CharField(
        max_length=6, choices=[("open", "open"), ("closed", "closed")], default="open"
    )

    class Meta:
        constraints = [
            models.UniqueConstraint(fields=["reservation", "currency"], name="folio_currency"),
            # Target of the composite foreign key that keeps charges in the folio's currency.
            models.UniqueConstraint(fields=["id", "currency"], name="folio_id_currency"),
        ]

    def __str__(self):
        return f"{self.reservation_id} {self.currency}"


class FolioCharge(HotelOwned):
    """Immutable (database trigger): corrections are reversals."""

    class Type(models.TextChoices):
        ROOM = "room"
        SERVICE = "service"
        TOURIST_TAX = "tourist_tax"
        PENALTY = "penalty"
        ADJUSTMENT = "adjustment"

    folio = models.ForeignKey(Folio, on_delete=models.PROTECT, related_name="charges")
    currency = models.CharField(max_length=3, choices=CURRENCY_CHOICES)
    type = models.CharField(max_length=12, choices=Type)
    source_id = models.UUIDField(null=True, help_text="Reservation room")
    service_date = models.DateField()
    quantity = models.IntegerField()
    unit_price = models.DecimalField(max_digits=14, decimal_places=2)
    net = models.DecimalField(max_digits=14, decimal_places=2)
    tax = models.DecimalField(max_digits=14, decimal_places=2)
    gross = models.DecimalField(max_digits=14, decimal_places=2)
    tax_rate_id = models.UUIDField(null=True)
    reverses = models.OneToOneField(
        "self", null=True, on_delete=models.PROTECT, related_name="reversal"
    )
    posted_by = models.ForeignKey(
        settings.AUTH_USER_MODEL, null=True, on_delete=models.PROTECT, related_name="+"
    )

    class Meta:
        ordering = ["service_date", "id"]

    def __str__(self):
        return f"{self.type} {self.gross} {self.currency}"
