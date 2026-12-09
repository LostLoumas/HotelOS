from django.conf import settings
from django.db import models

from apps.rooms.models import HotelOwned


class DataRequest(HotelOwned):
    """A person asking to see, correct or erase what is held about them."""

    class Type(models.TextChoices):
        ACCESS = "access"
        CORRECTION = "correction"
        ERASURE = "erasure"

    class Status(models.TextChoices):
        OPEN = "open"
        DONE = "done"
        REFUSED = "refused"

    guest = models.ForeignKey("guests.Guest", on_delete=models.PROTECT, related_name="requests")
    type = models.CharField(max_length=10, choices=Type)
    status = models.CharField(max_length=7, choices=Status, default=Status.OPEN)
    due_on = models.DateField()
    outcome_note = models.CharField(max_length=1000, blank=True)
    resolved_by = models.ForeignKey(
        settings.AUTH_USER_MODEL, null=True, on_delete=models.PROTECT, related_name="+"
    )
    resolved_at = models.DateTimeField(null=True)

    class Meta:
        ordering = ["-created_at"]

    def __str__(self):
        return f"{self.type} {self.status}"
