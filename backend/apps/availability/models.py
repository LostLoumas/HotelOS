from django.contrib.postgres.fields import DateRangeField
from django.db import models

from apps.rooms.models import HotelOwned


class Hold(HotelOwned):
    class Status(models.TextChoices):
        ACTIVE = "active"
        CONVERTED = "converted"
        RELEASED = "released"
        EXPIRED = "expired"

    token_hash = models.CharField(max_length=64, unique=True)
    expires_at = models.DateTimeField()
    status = models.CharField(max_length=10, choices=Status, default=Status.ACTIVE)

    class Meta:
        indexes = [models.Index(fields=["status", "expires_at"])]

    def __str__(self):
        return f"{self.status} until {self.expires_at}"


class RoomAllocation(HotelOwned):
    """The only record of who has a room on which nights.

    The database refuses two unreleased allocations of one room that overlap
    (constraint `availability_no_overlap`, added in a migration).
    """

    class Kind(models.TextChoices):
        HOLD = "hold"
        BOOKING = "booking"
        BLOCK = "block"

    room = models.ForeignKey("rooms.Room", on_delete=models.PROTECT, related_name="allocations")
    stay = DateRangeField(help_text="Nights, [arrival, departure)")
    kind = models.CharField(max_length=10, choices=Kind)
    hold = models.ForeignKey(Hold, null=True, on_delete=models.PROTECT, related_name="allocations")
    reservation_room = models.ForeignKey(
        "reservations.ReservationRoom",
        null=True,
        on_delete=models.PROTECT,
        related_name="allocations",
    )
    maintenance_request = models.ForeignKey(
        "maintenance.MaintenanceRequest",
        null=True,
        on_delete=models.PROTECT,
        related_name="allocations",
    )
    expires_at = models.DateTimeField(null=True)
    pinned = models.BooleanField(default=False)
    released_at = models.DateTimeField(null=True)

    class Meta:
        constraints = [
            models.CheckConstraint(
                name="allocation_one_source",
                condition=models.Q(
                    kind="hold",
                    hold__isnull=False,
                    reservation_room__isnull=True,
                    maintenance_request__isnull=True,
                    expires_at__isnull=False,
                )
                | models.Q(
                    kind="booking",
                    reservation_room__isnull=False,
                    hold__isnull=True,
                    maintenance_request__isnull=True,
                )
                | models.Q(
                    kind="block",
                    maintenance_request__isnull=False,
                    hold__isnull=True,
                    reservation_room__isnull=True,
                ),
            )
        ]
        indexes = [
            models.Index(
                fields=["expires_at"],
                condition=models.Q(released_at__isnull=True),
                name="allocation_expiry",
            )
        ]

    def __str__(self):
        return f"{self.kind} {self.room_id} {self.stay}"
