from django.conf import settings
from django.contrib.postgres.fields import ArrayField
from django.db import models

from apps.core.models import BaseModel
from apps.core.money import CURRENCY_CHOICES
from apps.localization.countries import LOCALE_CHOICES
from apps.rooms.models import HotelOwned


class Status(models.TextChoices):
    PENDING = "pending"
    AWAITING_PAYMENT = "awaiting_payment"
    CONFIRMED = "confirmed"
    CHECKED_IN = "checked_in"
    CHECKED_OUT = "checked_out"
    CANCELLED = "cancelled"
    NO_SHOW = "no_show"


UNCONFIRMED = (Status.PENDING, Status.AWAITING_PAYMENT)
CHANGEABLE = (*UNCONFIRMED, Status.CONFIRMED)


class Reservation(HotelOwned):
    class Source(models.TextChoices):
        WEBSITE = "website"
        WALK_IN = "walk_in"
        PHONE = "phone"
        EMAIL = "email"
        STAFF = "staff"
        OTHER = "other"

    reference = models.CharField(max_length=12, unique=True)
    guest = models.ForeignKey("guests.Guest", on_delete=models.PROTECT, related_name="reservations")
    status = models.CharField(max_length=20, choices=Status)
    source = models.CharField(max_length=10, choices=Source)
    group_name = models.CharField(max_length=200, blank=True)
    locale = models.CharField(max_length=5, choices=LOCALE_CHOICES)
    currency = models.CharField(max_length=3, choices=CURRENCY_CHOICES)
    promo_code = models.CharField(max_length=30, blank=True)
    special_requests = models.TextField(blank=True)
    payment_due_at = models.DateTimeField(null=True)
    created_by = models.ForeignKey(
        settings.AUTH_USER_MODEL, null=True, on_delete=models.PROTECT, related_name="+"
    )
    cancelled_at = models.DateTimeField(null=True)
    cancel_reason = models.CharField(max_length=300, blank=True)
    version = models.PositiveIntegerField(default=1)
    # Set by online bookings: how the guest said they will pay, and when they accepted the terms.
    payment_method = models.CharField(max_length=20, blank=True)
    terms_accepted_at = models.DateTimeField(null=True)

    class Meta:
        indexes = [
            models.Index(fields=["status", "payment_due_at"]),
            models.Index(fields=["hotel", "-id"]),
        ]

    def __str__(self):
        return self.reference


class ReservationRoom(HotelOwned):
    reservation = models.ForeignKey(Reservation, on_delete=models.PROTECT, related_name="rooms")
    category = models.ForeignKey("rooms.RoomCategory", on_delete=models.PROTECT, related_name="+")
    rate_plan = models.ForeignKey("pricing.RatePlan", on_delete=models.PROTECT, related_name="+")
    check_in = models.DateField()
    check_out = models.DateField()
    adults = models.PositiveSmallIntegerField()
    children_ages = ArrayField(models.PositiveSmallIntegerField(), default=list, blank=True)
    tourist_exempt = models.PositiveSmallIntegerField(default=0)
    services = models.JSONField(default=list, blank=True)
    status = models.CharField(max_length=20, choices=Status)
    arrived_at = models.DateTimeField(null=True)
    departed_at = models.DateTimeField(null=True)

    class Meta:
        constraints = [
            models.CheckConstraint(
                condition=models.Q(check_out__gt=models.F("check_in")), name="stay_dates"
            ),
            models.CheckConstraint(condition=models.Q(adults__gte=1), name="stay_adults"),
        ]
        indexes = [models.Index(fields=["hotel", "check_in", "check_out"])]
        ordering = ["id"]

    def __str__(self):
        return f"{self.reservation_id} {self.check_in}"


class RoomGuest(BaseModel):
    """Who sleeps in the room: the guest register."""

    line = models.ForeignKey(ReservationRoom, on_delete=models.CASCADE, related_name="occupants")
    guest = models.ForeignKey("guests.Guest", on_delete=models.PROTECT, related_name="stays")
    is_primary = models.BooleanField(default=False)

    class Meta:
        ordering = ["-is_primary", "id"]
        constraints = [
            models.UniqueConstraint(fields=["line", "guest"], name="room_guest_once"),
            models.UniqueConstraint(
                fields=["line"],
                condition=models.Q(is_primary=True),
                name="room_one_primary_guest",
            ),
        ]

    def __str__(self):
        return f"{self.guest_id} in {self.line_id}"


class StatusHistory(BaseModel):
    reservation = models.ForeignKey(Reservation, on_delete=models.CASCADE, related_name="history")
    from_status = models.CharField(max_length=20, blank=True)
    to_status = models.CharField(max_length=20)
    actor = models.ForeignKey(
        settings.AUTH_USER_MODEL, null=True, on_delete=models.PROTECT, related_name="+"
    )
    reason = models.CharField(max_length=300, blank=True)

    class Meta:
        ordering = ["id"]

    def __str__(self):
        return f"{self.from_status}->{self.to_status}"


class ReservationNote(BaseModel):
    reservation = models.ForeignKey(Reservation, on_delete=models.CASCADE, related_name="notes")
    author = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name="+")
    body = models.TextField()

    class Meta:
        ordering = ["id"]

    def __str__(self):
        return self.body[:40]
