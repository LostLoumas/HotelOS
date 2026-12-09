from django.conf import settings
from django.contrib.postgres.fields import ArrayField
from django.db import models

from apps.core.crypto import EncryptedTextField
from apps.core.money import CURRENCY_CHOICES
from apps.rooms.models import HotelOwned


class Folio(HotelOwned):
    """A bill in one currency."""

    reservation = models.ForeignKey(
        "reservations.Reservation", on_delete=models.PROTECT, related_name="folios"
    )
    currency = models.CharField(max_length=3, choices=CURRENCY_CHOICES)
    status = models.CharField(
        max_length=6, choices=[("open", "open"), ("closed", "closed")], default="open"
    )

    class Meta:
        constraints = [
            models.UniqueConstraint(fields=["reservation", "currency"], name="folio_currency"),
            # Target of the composite foreign key that keeps charges in the folio's currency.
            models.UniqueConstraint(fields=["id", "currency"], name="folio_id_currency"),
        ]

    def __str__(self):
        return f"{self.reservation_id} {self.currency}"


class FolioCharge(HotelOwned):
    """Immutable (database trigger): corrections are reversals."""

    class Type(models.TextChoices):
        ROOM = "room"
        SERVICE = "service"
        TOURIST_TAX = "tourist_tax"
        PENALTY = "penalty"
        ADJUSTMENT = "adjustment"

    folio = models.ForeignKey(Folio, on_delete=models.PROTECT, related_name="charges")
    currency = models.CharField(max_length=3, choices=CURRENCY_CHOICES)
    type = models.CharField(max_length=12, choices=Type)
    source_id = models.UUIDField(null=True, help_text="Reservation room")
    description = models.JSONField(default=dict, blank=True, help_text="Translated, for extras")
    service_date = models.DateField()
    quantity = models.IntegerField()
    unit_price = models.DecimalField(max_digits=14, decimal_places=2)
    net = models.DecimalField(max_digits=14, decimal_places=2)
    tax = models.DecimalField(max_digits=14, decimal_places=2)
    gross = models.DecimalField(max_digits=14, decimal_places=2)
    tax_rate_id = models.UUIDField(null=True)
    reverses = models.OneToOneField(
        "self", null=True, on_delete=models.PROTECT, related_name="reversal"
    )
    posted_by = models.ForeignKey(
        settings.AUTH_USER_MODEL, null=True, on_delete=models.PROTECT, related_name="+"
    )

    class Meta:
        ordering = ["service_date", "id"]

    def __str__(self):
        return f"{self.type} {self.gross} {self.currency}"


class Method(models.TextChoices):
    CARD = "card"
    MB_WAY = "mb_way"
    MULTIBANCO = "multibanco"
    MULTICAIXA_EXPRESS = "multicaixa_express"
    QR = "qr"
    CASH = "cash"
    TPA = "tpa"
    BANK_TRANSFER = "bank_transfer"


OFFLINE_METHODS = (Method.CASH, Method.TPA, Method.BANK_TRANSFER)
ONLINE_METHODS = tuple(m for m in Method if m not in OFFLINE_METHODS)


class ProviderAccount(HotelOwned):
    """A merchant account at a payment provider. The credentials are write-only."""

    class Mode(models.TextChoices):
        SANDBOX = "sandbox"
        LIVE = "live"

    provider = models.CharField(max_length=20)
    method_types = ArrayField(models.CharField(max_length=20, choices=Method))
    mode = models.CharField(max_length=7, choices=Mode, default=Mode.SANDBOX)
    credentials = EncryptedTextField(blank=True, help_text="JSON")
    is_active = models.BooleanField(default=False)

    class Meta:
        ordering = ["provider", "id"]
        constraints = [
            models.UniqueConstraint(fields=["hotel", "provider"], name="provider_once_per_hotel")
        ]

    def __str__(self):
        return f"{self.provider} ({self.mode})"


class Payment(HotelOwned):
    class Status(models.TextChoices):
        PENDING = "pending"
        PROCESSING = "processing"
        PAID = "paid"
        FAILED = "failed"
        EXPIRED = "expired"
        PARTIALLY_REFUNDED = "partially_refunded"
        REFUNDED = "refunded"

    class Purpose(models.TextChoices):
        DEPOSIT = "deposit"
        BALANCE = "balance"
        FULL = "full"

    folio = models.ForeignKey(Folio, on_delete=models.PROTECT, related_name="payments")
    currency = models.CharField(max_length=3, choices=CURRENCY_CHOICES)
    amount = models.DecimalField(max_digits=14, decimal_places=2)
    method = models.CharField(max_length=20, choices=Method)
    provider_account = models.ForeignKey(
        ProviderAccount, null=True, on_delete=models.PROTECT, related_name="payments"
    )
    purpose = models.CharField(max_length=7, choices=Purpose)
    status = models.CharField(max_length=20, choices=Status, default=Status.PENDING)
    provider_ref = models.CharField(max_length=255, blank=True)
    reference = models.CharField(max_length=100, blank=True, help_text="Slip or transfer number")
    idempotency_key = models.CharField(max_length=200, unique=True)
    instructions = models.JSONField(default=dict, blank=True, help_text="What the payer does next")
    attention = models.CharField(max_length=30, blank=True, help_text="Needs a person to look")
    expires_at = models.DateTimeField(null=True)
    paid_at = models.DateTimeField(null=True)
    recorded_by = models.ForeignKey(
        settings.AUTH_USER_MODEL, null=True, on_delete=models.PROTECT, related_name="+"
    )

    class Meta:
        ordering = ["-created_at"]
        indexes = [models.Index(fields=["status", "updated_at"])]
        constraints = [
            models.CheckConstraint(condition=models.Q(amount__gt=0), name="payment_positive"),
            models.UniqueConstraint(fields=["id", "currency"], name="payment_id_currency"),
            models.UniqueConstraint(
                fields=["provider_account", "provider_ref"],
                condition=~models.Q(provider_ref=""),
                name="payment_provider_ref",
            ),
        ]

    def __str__(self):
        return f"{self.method} {self.amount} {self.currency} {self.status}"


# Statuses in which the money was received (some of it may have gone back since).
RECEIVED = (Payment.Status.PAID, Payment.Status.PARTIALLY_REFUNDED, Payment.Status.REFUNDED)
OPEN = (Payment.Status.PENDING, Payment.Status.PROCESSING)


class Refund(HotelOwned):
    class Status(models.TextChoices):
        REQUESTED = "requested"  # waiting for a second person
        PROCESSING = "processing"
        SUCCEEDED = "succeeded"
        FAILED = "failed"
        REJECTED = "rejected"

    payment = models.ForeignKey(Payment, on_delete=models.PROTECT, related_name="refunds")
    currency = models.CharField(max_length=3, choices=CURRENCY_CHOICES)
    amount = models.DecimalField(max_digits=14, decimal_places=2)
    status = models.CharField(max_length=10, choices=Status)
    reason = models.CharField(max_length=300)
    reference = models.CharField(max_length=100, blank=True)
    provider_ref = models.CharField(max_length=255, blank=True)
    idempotency_key = models.CharField(max_length=200, unique=True)
    requested_by = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name="+"
    )
    approved_by = models.ForeignKey(
        settings.AUTH_USER_MODEL, null=True, on_delete=models.PROTECT, related_name="+"
    )
    completed_at = models.DateTimeField(null=True)

    class Meta:
        ordering = ["-created_at"]
        constraints = [
            models.CheckConstraint(condition=models.Q(amount__gt=0), name="refund_positive")
        ]

    def __str__(self):
        return f"{self.amount} {self.currency} {self.status}"


class WebhookEvent(HotelOwned):
    provider_account = models.ForeignKey(
        ProviderAccount, on_delete=models.PROTECT, related_name="events"
    )
    external_id = models.CharField(max_length=255)
    kind = models.CharField(max_length=10)
    object_ref = models.CharField(max_length=255, blank=True)
    event_type = models.CharField(max_length=100)
    processed_at = models.DateTimeField(null=True)

    class Meta:
        constraints = [
            models.UniqueConstraint(fields=["provider_account", "external_id"], name="webhook_once")
        ]

    def __str__(self):
        return f"{self.event_type} {self.external_id}"


class PaymentSettings(HotelOwned):
    # Per currency, as strings: refunds above this need a second person. Absent means no limit.
    refund_approval_above = models.JSONField(default=dict, blank=True)

    class Meta:
        constraints = [
            models.UniqueConstraint(fields=["hotel"], name="payment_settings_once_per_hotel")
        ]

    def __str__(self):
        return f"Payment settings {self.hotel_id}"


class ReconciliationBatch(HotelOwned):
    """One statement (provider settlements or a bank export), always in one currency."""

    provider_account = models.ForeignKey(
        ProviderAccount, null=True, on_delete=models.PROTECT, related_name="+"
    )
    currency = models.CharField(max_length=3, choices=CURRENCY_CHOICES)
    label = models.CharField(max_length=200)
    created_by = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name="+"
    )

    class Meta:
        ordering = ["-created_at"]

    def __str__(self):
        return self.label


class ReconciliationLine(HotelOwned):
    class Status(models.TextChoices):
        MATCHED = "matched"
        MISMATCH = "mismatch"
        UNMATCHED = "unmatched"

    batch = models.ForeignKey(ReconciliationBatch, on_delete=models.CASCADE, related_name="lines")
    payment = models.ForeignKey(
        Payment, null=True, on_delete=models.PROTECT, related_name="reconciliations"
    )
    external_ref = models.CharField(max_length=255)
    amount = models.DecimalField(max_digits=14, decimal_places=2)
    fee = models.DecimalField(max_digits=14, decimal_places=2, default=0)
    status = models.CharField(max_length=9, choices=Status)

    class Meta:
        ordering = ["created_at", "id"]
        constraints = [
            # A payment can be settled once.
            models.UniqueConstraint(
                fields=["payment"],
                condition=models.Q(status="matched"),
                name="payment_matched_once",
            )
        ]

    def __str__(self):
        return f"{self.external_ref} {self.amount} {self.status}"
