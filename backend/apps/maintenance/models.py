from django.conf import settings
from django.db import models

from apps.rooms.models import HotelOwned


class MaintenanceRequest(HotelOwned):
    class Type(models.TextChoices):
        REPAIR = "repair"
        BLOCK = "block"

    class Priority(models.TextChoices):
        LOW = "low"
        NORMAL = "normal"
        HIGH = "high"
        URGENT = "urgent"

    class Status(models.TextChoices):
        OPEN = "open"
        IN_PROGRESS = "in_progress"
        RESOLVED = "resolved"
        CANCELLED = "cancelled"

    room = models.ForeignKey("rooms.Room", on_delete=models.PROTECT, related_name="+")
    type = models.CharField(max_length=10, choices=Type, default=Type.REPAIR)
    title = models.CharField(max_length=200)
    description = models.TextField(blank=True)
    priority = models.CharField(max_length=10, choices=Priority, default=Priority.NORMAL)
    status = models.CharField(max_length=12, choices=Status, default=Status.OPEN)
    reported_by = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name="+"
    )
    resolved_at = models.DateTimeField(null=True)

    class Meta:
        ordering = ["-id"]

    def __str__(self):
        return self.title
