from django.contrib.postgres.fields import ArrayField
from django.db import models

from apps.core.money import CURRENCY_CHOICES
from apps.rooms.models import HotelOwned

PERCENT_OR_FIXED = [("percent", "percent"), ("fixed", "fixed")]


class CancellationPolicy(HotelOwned):
    name = models.JSONField()
    # [{"days_before": 7, "penalty_type": "percent"|"nights"|"fixed", "value": "50"}]
    tiers = models.JSONField(default=list, blank=True)
    no_show_percent = models.DecimalField(max_digits=5, decimal_places=2, default=100)

    class Meta:
        ordering = ["id"]

    def __str__(self):
        return str(self.name)


class DepositPolicy(HotelOwned):
    class Type(models.TextChoices):
        PERCENT = "percent"
        NIGHTS = "nights"
        FIXED = "fixed"

    name = models.JSONField()
    type = models.CharField(max_length=10, choices=Type)
    value = models.DecimalField(max_digits=14, decimal_places=2)
    due_days_before = models.PositiveSmallIntegerField(
        null=True, blank=True, help_text="Empty: due on booking"
    )

    class Meta:
        ordering = ["id"]

    def __str__(self):
        return str(self.name)


class RatePlan(HotelOwned):
    code = models.SlugField(max_length=40)
    name = models.JSONField()
    currency = models.CharField(max_length=3, choices=CURRENCY_CHOICES)
    cancellation_policy = models.ForeignKey(CancellationPolicy, on_delete=models.PROTECT)
    deposit_policy = models.ForeignKey(
        DepositPolicy, null=True, blank=True, on_delete=models.PROTECT
    )
    min_stay = models.PositiveSmallIntegerField(default=1)
    max_stay = models.PositiveSmallIntegerField(null=True, blank=True)
    is_public = models.BooleanField(default=True)
    is_active = models.BooleanField(default=True)

    class Meta:
        constraints = [models.UniqueConstraint(fields=["hotel", "code"], name="rate_plan_code")]
        ordering = ["code"]

    def __str__(self):
        return self.code


class RateRule(HotelOwned):
    class Kind(models.TextChoices):
        STANDARD = "standard"
        SEASONAL = "seasonal"
        WEEKEND = "weekend"
        EVENT = "event"
        PROMO = "promo"

    rate_plan = models.ForeignKey(RatePlan, on_delete=models.CASCADE, related_name="rules")
    category = models.ForeignKey("rooms.RoomCategory", on_delete=models.CASCADE, related_name="+")
    kind = models.CharField(max_length=10, choices=Kind)
    start_date = models.DateField(null=True, blank=True)
    end_date = models.DateField(null=True, blank=True, help_text="Last night, inclusive")
    weekdays = ArrayField(
        models.PositiveSmallIntegerField(), default=list, blank=True, help_text="1 Monday…7 Sunday"
    )
    nightly_price = models.DecimalField(max_digits=14, decimal_places=2)
    priority = models.PositiveSmallIntegerField(default=0)
    closed_to_arrival = models.BooleanField(default=False)

    class Meta:
        constraints = [
            models.CheckConstraint(condition=models.Q(nightly_price__gte=0), name="rule_price")
        ]
        ordering = ["rate_plan", "category", "priority", "start_date"]

    def __str__(self):
        return f"{self.kind} {self.nightly_price}"


class OccupancyFee(HotelOwned):
    """Charged for guests beyond the category's base occupancy."""

    rate_plan = models.ForeignKey(RatePlan, on_delete=models.CASCADE, related_name="fees")
    guest_type = models.CharField(max_length=5, choices=[("adult", "adult"), ("child", "child")])
    age_from = models.PositiveSmallIntegerField(default=0)
    age_to = models.PositiveSmallIntegerField(default=17)
    amount = models.DecimalField(max_digits=14, decimal_places=2, help_text="Per night")

    class Meta:
        ordering = ["rate_plan", "guest_type", "age_from"]

    def __str__(self):
        return f"{self.guest_type} {self.amount}"


class LengthDiscount(HotelOwned):
    rate_plan = models.ForeignKey(
        RatePlan, on_delete=models.CASCADE, related_name="length_discounts"
    )
    min_nights = models.PositiveSmallIntegerField()
    percent = models.DecimalField(max_digits=5, decimal_places=2)

    class Meta:
        constraints = [
            models.UniqueConstraint(fields=["rate_plan", "min_nights"], name="length_discount_n"),
            models.CheckConstraint(
                condition=models.Q(percent__gt=0, percent__lte=100), name="length_discount_pct"
            ),
        ]
        ordering = ["rate_plan", "min_nights"]

    def __str__(self):
        return f"{self.min_nights}+ nights -{self.percent}%"


class Promotion(HotelOwned):
    code = models.CharField(max_length=30)
    discount_type = models.CharField(max_length=10, choices=PERCENT_OR_FIXED)
    value = models.DecimalField(max_digits=14, decimal_places=2)
    currency = models.CharField(max_length=3, choices=CURRENCY_CHOICES, blank=True)
    book_from = models.DateField(null=True, blank=True)
    book_to = models.DateField(null=True, blank=True)
    stay_from = models.DateField(null=True, blank=True)
    stay_to = models.DateField(null=True, blank=True)
    min_nights = models.PositiveSmallIntegerField(default=1)
    usage_limit = models.PositiveIntegerField(null=True, blank=True)
    used_count = models.PositiveIntegerField(default=0)
    is_active = models.BooleanField(default=True)

    class Meta:
        constraints = [
            models.UniqueConstraint(fields=["hotel", "code"], name="promotion_code"),
            models.CheckConstraint(condition=models.Q(value__gt=0), name="promotion_value"),
        ]
        ordering = ["code"]

    def __str__(self):
        return self.code


class Quote(HotelOwned):
    request = models.JSONField()
    result = models.JSONField()
    currency = models.CharField(max_length=3, choices=CURRENCY_CHOICES)
    total = models.DecimalField(max_digits=14, decimal_places=2)
    expires_at = models.DateTimeField()

    def __str__(self):
        return f"{self.total} {self.currency}"


class PriceSnapshot(HotelOwned):
    """Immutable (database trigger). A modification adds a new version."""

    reservation_room = models.ForeignKey(
        "reservations.ReservationRoom", on_delete=models.PROTECT, related_name="snapshots"
    )
    version = models.PositiveSmallIntegerField()
    currency = models.CharField(max_length=3, choices=CURRENCY_CHOICES)
    data = models.JSONField()
    total = models.DecimalField(max_digits=14, decimal_places=2)
    reason = models.CharField(max_length=40)

    class Meta:
        constraints = [
            models.UniqueConstraint(fields=["reservation_room", "version"], name="snapshot_version")
        ]
        ordering = ["version"]

    def __str__(self):
        return f"{self.reservation_room_id} v{self.version}"
