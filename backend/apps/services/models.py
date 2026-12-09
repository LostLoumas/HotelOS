from django.db import models

from apps.core.money import CURRENCY_CHOICES
from apps.rooms.models import HotelOwned


class Service(HotelOwned):
    class Kind(models.TextChoices):
        BREAKFAST = "breakfast"
        RESTAURANT = "restaurant"
        LAUNDRY = "laundry"
        TRANSFER = "transfer"
        PARKING = "parking"
        SPA = "spa"
        ROOM_SERVICE = "room_service"
        EXTRA_BED = "extra_bed"
        TOUR = "tour"
        OTHER = "other"

    class Basis(models.TextChoices):
        PER_STAY = "per_stay"
        PER_NIGHT = "per_night"
        PER_PERSON = "per_person"
        PER_PERSON_NIGHT = "per_person_night"
        PER_UNIT = "per_unit"

    code = models.SlugField(max_length=40)
    kind = models.CharField(max_length=20, choices=Kind)
    name = models.JSONField()
    price = models.DecimalField(max_digits=14, decimal_places=2)
    currency = models.CharField(max_length=3, choices=CURRENCY_CHOICES)
    price_basis = models.CharField(max_length=20, choices=Basis)
    tax_category = models.ForeignKey(
        "taxation.TaxCategory", on_delete=models.PROTECT, related_name="+"
    )
    bookable_online = models.BooleanField(default=False)
    is_active = models.BooleanField(default=True)

    class Meta:
        constraints = [
            models.UniqueConstraint(fields=["hotel", "code"], name="service_code"),
            models.CheckConstraint(condition=models.Q(price__gte=0), name="service_price"),
        ]
        ordering = ["code"]

    def __str__(self):
        return self.code
