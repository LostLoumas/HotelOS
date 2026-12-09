from django.conf import settings
from django.contrib.postgres.fields import ArrayField
from django.db import models

from apps.core.money import CURRENCY_CHOICES
from apps.rooms.models import HotelOwned


class TaxJurisdiction(HotelOwned):
    country_code = models.CharField(max_length=2)
    municipality = models.CharField(max_length=100, blank=True)

    class Meta:
        constraints = [
            models.UniqueConstraint(
                fields=["hotel", "country_code", "municipality"], name="jurisdiction_unique"
            )
        ]
        ordering = ["country_code", "municipality"]

    def __str__(self):
        return f"{self.country_code} {self.municipality}".strip()


class TaxCategory(HotelOwned):
    code = models.SlugField(max_length=40)
    name = models.JSONField()

    class Meta:
        constraints = [models.UniqueConstraint(fields=["hotel", "code"], name="tax_category_code")]
        ordering = ["code"]

    def __str__(self):
        return self.code


class Verifiable(HotelOwned):
    """Regulatory data signed off by an accountant. A live hotel uses verified rows only."""

    valid_from = models.DateField()
    valid_to = models.DateField(null=True, blank=True, help_text="Inclusive. Empty: open ended.")
    note = models.CharField(max_length=300, blank=True)
    verified_by = models.ForeignKey(
        settings.AUTH_USER_MODEL, null=True, on_delete=models.PROTECT, related_name="+"
    )
    verified_at = models.DateTimeField(null=True)

    class Meta:
        abstract = True


class TaxRate(Verifiable):
    jurisdiction = models.ForeignKey(TaxJurisdiction, on_delete=models.PROTECT)
    category = models.ForeignKey(TaxCategory, on_delete=models.PROTECT)
    tax_code = models.CharField(max_length=20)
    rate = models.DecimalField(max_digits=7, decimal_places=4, help_text="Percent")
    exemption_reason = models.CharField(max_length=200, blank=True)

    class Meta:
        constraints = [
            models.CheckConstraint(
                condition=models.Q(rate__gte=0, rate__lte=100), name="tax_rate_range"
            ),
            models.CheckConstraint(
                condition=models.Q(valid_to__isnull=True)
                | models.Q(valid_to__gte=models.F("valid_from")),
                name="tax_rate_period",
            ),
        ]
        ordering = ["category__code", "-valid_from"]

    def __str__(self):
        return f"{self.tax_code} {self.rate}%"


class TouristTaxRule(Verifiable):
    class Basis(models.TextChoices):
        PERSON_NIGHT = "person_night"
        ROOM_NIGHT = "room_night"
        PERCENT = "percent"

    jurisdiction = models.ForeignKey(TaxJurisdiction, on_delete=models.PROTECT)
    basis = models.CharField(max_length=20, choices=Basis)
    amount = models.DecimalField(max_digits=14, decimal_places=2, help_text="Money, or percent")
    currency = models.CharField(max_length=3, choices=CURRENCY_CHOICES)
    max_nights = models.PositiveSmallIntegerField(null=True, blank=True)
    min_age = models.PositiveSmallIntegerField(default=0)
    months = ArrayField(
        models.PositiveSmallIntegerField(), default=list, blank=True, help_text="Empty: all year"
    )
    vat_category = models.ForeignKey(
        TaxCategory, null=True, blank=True, on_delete=models.PROTECT, related_name="+"
    )

    class Meta:
        constraints = [
            models.CheckConstraint(condition=models.Q(amount__gte=0), name="tourist_amount")
        ]
        ordering = ["-valid_from"]

    def __str__(self):
        return f"{self.basis} {self.amount}"
