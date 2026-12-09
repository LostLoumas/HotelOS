"""What the public site says, and whether and how it takes bookings."""

from django.db import models

from apps.core.models import BaseModel
from apps.rooms.models import HotelOwned


class SiteContent(BaseModel):
    hotel = models.OneToOneField("hotels.Hotel", on_delete=models.CASCADE, related_name="site")
    # Translated text, keyed by locale. Written by the hotel: nothing is generated.
    tagline = models.JSONField(default=dict, blank=True)
    description = models.JSONField(default=dict, blank=True)
    dining = models.JSONField(default=dict, blank=True)
    location = models.JSONField(default=dict, blank=True)
    privacy_policy = models.JSONField(default=dict, blank=True)
    terms = models.JSONField(default=dict, blank=True)
    map_url = models.URLField(max_length=500, blank=True)
    # Online booking stays closed until the hotel chooses how it is paid.
    pay_at_hotel = models.BooleanField(default=False)
    bank_transfer = models.BooleanField(default=False)
    bank_details = models.TextField(blank=True)
    transfer_days = models.PositiveSmallIntegerField(default=3)

    def __str__(self):
        return f"Website of {self.hotel_id}"


class GalleryPhoto(HotelOwned):
    image = models.ImageField(upload_to="gallery/", max_length=200)
    alt = models.JSONField(default=dict, blank=True)
    sort_order = models.PositiveSmallIntegerField(default=0)
    is_hero = models.BooleanField(default=False)

    class Meta:
        ordering = ["sort_order", "id"]

    def __str__(self):
        return self.image.name


class Testimonial(HotelOwned):
    quote = models.JSONField()
    author = models.CharField(max_length=100)
    source = models.CharField(max_length=100, blank=True)
    sort_order = models.PositiveSmallIntegerField(default=0)
    is_published = models.BooleanField(default=False)

    class Meta:
        ordering = ["sort_order", "id"]

    def __str__(self):
        return self.author
