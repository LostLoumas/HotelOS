from django.conf import settings
from django.db import models

from apps.core.models import BaseModel
from apps.rooms.models import HotelOwned


class Task(HotelOwned):
    class Type(models.TextChoices):
        DEPARTURE = "departure"
        STAYOVER = "stayover"
        DEEP = "deep"
        INSPECTION = "inspection"

    class Status(models.TextChoices):
        PENDING = "pending"
        IN_PROGRESS = "in_progress"
        DONE = "done"
        INSPECTED = "inspected"

    class Priority(models.TextChoices):
        NORMAL = "normal"
        HIGH = "high"

    room = models.ForeignKey("rooms.Room", on_delete=models.PROTECT, related_name="+")
    date = models.DateField()
    type = models.CharField(max_length=10, choices=Type)
    status = models.CharField(max_length=11, choices=Status, default=Status.PENDING)
    priority = models.CharField(max_length=6, choices=Priority, default=Priority.NORMAL)
    assignee = models.ForeignKey(
        settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.PROTECT, related_name="+"
    )
    notes = models.TextField(blank=True)

    class Meta:
        ordering = ["date", "-priority", "room__number", "id"]
        indexes = [models.Index(fields=["hotel", "date", "status"])]
        constraints = [
            models.UniqueConstraint(
                fields=["room", "date", "type"],
                condition=models.Q(status__in=["pending", "in_progress"]),
                name="one_open_task",
            )
        ]

    def __str__(self):
        return f"{self.type} {self.room_id} {self.date}"


class TaskEvent(BaseModel):
    """The history of a task, including inspections and staff notes."""

    task = models.ForeignKey(Task, on_delete=models.CASCADE, related_name="events")
    actor = models.ForeignKey(
        settings.AUTH_USER_MODEL, null=True, on_delete=models.PROTECT, related_name="+"
    )
    from_status = models.CharField(max_length=11, blank=True)
    to_status = models.CharField(max_length=11)
    note = models.CharField(max_length=500, blank=True)

    class Meta:
        ordering = ["id"]

    def __str__(self):
        return f"{self.from_status}->{self.to_status}"
