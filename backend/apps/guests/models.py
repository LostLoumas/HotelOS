from django.db import models

from apps.localization.countries import LOCALE_CHOICES
from apps.rooms.models import HotelOwned


class Guest(HotelOwned):
    full_name = models.CharField(max_length=200)
    email = models.EmailField(blank=True)
    phone = models.CharField(max_length=30, blank=True)
    nationality = models.CharField(max_length=2, blank=True)
    residence_country = models.CharField(max_length=2, blank=True)
    address = models.JSONField(default=dict, blank=True)
    nif = models.CharField(max_length=20, blank=True)
    preferred_locale = models.CharField(max_length=5, choices=LOCALE_CHOICES, blank=True)

    class Meta:
        indexes = [models.Index(models.functions.Lower("email"), name="guest_email")]

    def __str__(self):
        return self.full_name
