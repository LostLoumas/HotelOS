from django.contrib.postgres.fields import ArrayField
from django.db import models

from apps.core.models import BaseModel


class HotelOwned(BaseModel):
    hotel = models.ForeignKey("hotels.Hotel", on_delete=models.PROTECT, related_name="+")

    class Meta:
        abstract = True


class Amenity(HotelOwned):
    code = models.SlugField(max_length=40)
    name = models.JSONField()
    icon = models.CharField(max_length=40, blank=True)

    class Meta:
        constraints = [models.UniqueConstraint(fields=["hotel", "code"], name="amenity_code")]
        ordering = ["code"]

    def __str__(self):
        return self.code


class RoomCategory(HotelOwned):
    code = models.CharField(max_length=20)
    slug = models.SlugField(max_length=80)
    name = models.JSONField()
    description = models.JSONField(default=dict, blank=True)
    max_adults = models.PositiveSmallIntegerField()
    max_children = models.PositiveSmallIntegerField(default=0)
    max_occupancy = models.PositiveSmallIntegerField()
    base_occupancy = models.PositiveSmallIntegerField()
    size_m2 = models.PositiveSmallIntegerField(null=True, blank=True)
    beds = ArrayField(models.CharField(max_length=40), default=list, blank=True)
    sort_order = models.PositiveSmallIntegerField(default=0)
    is_published = models.BooleanField(default=False)
    amenities = models.ManyToManyField(Amenity, blank=True, related_name="categories")

    class Meta:
        constraints = [
            models.UniqueConstraint(fields=["hotel", "code"], name="category_code"),
            models.UniqueConstraint(fields=["hotel", "slug"], name="category_slug"),
            models.CheckConstraint(
                condition=models.Q(
                    max_adults__gte=1,
                    base_occupancy__gte=1,
                    base_occupancy__lte=models.F("max_occupancy"),
                    max_adults__lte=models.F("max_occupancy"),
                ),
                name="category_occupancy",
            ),
        ]
        ordering = ["sort_order", "code"]

    def __str__(self):
        return self.code


class CategoryPhoto(HotelOwned):
    category = models.ForeignKey(RoomCategory, on_delete=models.CASCADE, related_name="photos")
    image = models.ImageField(upload_to="rooms/", max_length=200)
    alt = models.JSONField(default=dict, blank=True)
    sort_order = models.PositiveSmallIntegerField(default=0)

    class Meta:
        ordering = ["sort_order", "id"]

    def __str__(self):
        return self.image.name


class Room(HotelOwned):
    class ServiceState(models.TextChoices):
        IN_SERVICE = "in_service"
        OUT_OF_SERVICE = "out_of_service"

    class Housekeeping(models.TextChoices):
        DIRTY = "dirty"
        CLEANING = "cleaning"
        CLEAN = "clean"
        INSPECTED = "inspected"

    category = models.ForeignKey(RoomCategory, on_delete=models.PROTECT, related_name="rooms")
    number = models.CharField(max_length=10)
    floor = models.CharField(max_length=10, blank=True)
    service_state = models.CharField(
        max_length=20, choices=ServiceState, default=ServiceState.IN_SERVICE
    )
    housekeeping_status = models.CharField(
        max_length=10, choices=Housekeeping, default=Housekeeping.CLEAN
    )
    notes = models.TextField(blank=True)

    class Meta:
        constraints = [models.UniqueConstraint(fields=["hotel", "number"], name="room_number")]
        ordering = ["number"]

    def __str__(self):
        return self.number
