import datetime

from django.conf import settings
from django.contrib.postgres.fields import ArrayField
from django.db import models

from apps.core.models import BaseModel
from apps.core.money import CURRENCY_CHOICES
from apps.localization.countries import COUNTRY_CHOICES, LOCALE_CHOICES


class Hotel(BaseModel):
    class Status(models.TextChoices):
        SETUP = "setup"
        LIVE = "live"

    name = models.CharField(max_length=200, blank=True)
    legal_name = models.CharField(max_length=200, blank=True)
    country_code = models.CharField(max_length=2, choices=COUNTRY_CHOICES, blank=True)
    nif = models.CharField(max_length=20, blank=True)
    address = models.JSONField(default=dict, blank=True)
    municipality = models.CharField(max_length=100, blank=True)
    phone = models.CharField(max_length=30, blank=True)
    email = models.EmailField(blank=True)
    timezone = models.CharField(max_length=64, blank=True)
    default_currency = models.CharField(max_length=3, choices=CURRENCY_CHOICES, blank=True)
    default_locale = models.CharField(max_length=5, choices=LOCALE_CHOICES, blank=True)
    status = models.CharField(max_length=10, choices=Status, default=Status.SETUP)

    class Meta:
        constraints = [
            models.CheckConstraint(
                condition=models.Q(country_code__in=["", "PT", "AO"]), name="hotel_country"
            ),
            models.CheckConstraint(
                condition=models.Q(status="setup") | ~models.Q(country_code=""),
                name="hotel_live_needs_country",
            ),
        ]

    def __str__(self):
        return self.name or str(self.id)

    @property
    def is_configured(self) -> bool:
        return bool(self.country_code)


class HotelSettings(BaseModel):
    hotel = models.OneToOneField(Hotel, on_delete=models.CASCADE, related_name="settings")
    check_in_time = models.TimeField(default=datetime.time(15, 0))
    check_out_time = models.TimeField(default=datetime.time(11, 0))
    hold_minutes = models.PositiveSmallIntegerField(default=15)
    prices_include_tax = models.BooleanField(default=True)
    enabled_locales = ArrayField(
        models.CharField(max_length=5, choices=LOCALE_CHOICES), default=list
    )
    # Retention periods are legal decisions, so there is no default.
    retention_days_documents = models.PositiveIntegerField(null=True, blank=True)
    retention_years_guest = models.PositiveSmallIntegerField(null=True, blank=True)
    booking_cutoff = models.TimeField(null=True, blank=True)
    branding = models.JSONField(default=dict, blank=True)

    class Meta:
        constraints = [
            models.CheckConstraint(
                condition=models.Q(hold_minutes__gte=1, hold_minutes__lte=1440),
                name="hold_minutes_range",
            )
        ]

    def __str__(self):
        return f"Settings for {self.hotel_id}"


class ExchangeRate(BaseModel):
    """Immutable (database trigger): a correction is a new row with a later effective time."""

    hotel = models.ForeignKey(Hotel, on_delete=models.PROTECT, related_name="exchange_rates")
    base = models.CharField(max_length=3, choices=CURRENCY_CHOICES)
    quote = models.CharField(max_length=3, choices=CURRENCY_CHOICES)
    rate = models.DecimalField(max_digits=18, decimal_places=8)
    effective_at = models.DateTimeField()
    source = models.CharField(max_length=200)
    entered_by = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name="+"
    )

    class Meta:
        constraints = [
            models.CheckConstraint(condition=models.Q(rate__gt=0), name="exchange_rate_positive"),
            models.CheckConstraint(
                condition=~models.Q(base=models.F("quote")), name="exchange_rate_pair"
            ),
        ]

    def __str__(self):
        return f"{self.base}/{self.quote} {self.rate}"
