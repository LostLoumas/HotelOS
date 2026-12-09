from django.db import models

from apps.core.crypto import EncryptedTextField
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
    # Asked at the desk, only where a guest register needs them.
    surname = models.CharField(max_length=100, blank=True)
    given_name = models.CharField(max_length=100, blank=True)
    birth_date = models.DateField(null=True, blank=True)
    birth_place = models.CharField(max_length=100, blank=True)
    residence_place = models.CharField(max_length=100, blank=True)
    anonymised_at = models.DateTimeField(null=True)

    class Meta:
        indexes = [models.Index(models.functions.Lower("email"), name="guest_email")]

    def __str__(self):
        return self.full_name

    def save(self, *args, **kwargs):
        # Typed by hand at the desk, and copied as they are into the guest register.
        self.nationality = self.nationality.upper()
        self.residence_country = self.residence_country.upper()
        super().save(*args, **kwargs)


class GuestDocument(HotelOwned):
    class Type(models.TextChoices):
        PASSPORT = "passport"
        ID_CARD = "id_card"
        OTHER = "other"

    guest = models.ForeignKey(Guest, on_delete=models.CASCADE, related_name="documents")
    type = models.CharField(max_length=10, choices=Type)
    number = EncryptedTextField()
    issuing_country = models.CharField(max_length=2)
    expires_on = models.DateField(null=True, blank=True)

    class Meta:
        ordering = ["-created_at"]

    def __str__(self):
        return f"{self.type} of {self.guest_id}"

    def save(self, *args, **kwargs):
        self.issuing_country = self.issuing_country.upper()
        super().save(*args, **kwargs)
