"""Fiscal documents as issued by certified software. HotelOS records them; it never makes them."""

from django.conf import settings
from django.db import models

from apps.core.crypto import EncryptedTextField
from apps.core.money import CURRENCY_CHOICES
from apps.rooms.models import HotelOwned

ADAPTERS = [("manual", "Recorded by hand"), ("fake", "Test only")]


class FiscalProviderConfig(HotelOwned):
    adapter = models.CharField(max_length=20, choices=ADAPTERS)
    credentials = EncryptedTextField(blank=True, help_text="JSON")
    software_name = models.CharField(max_length=100, blank=True)

    class Meta:
        constraints = [models.UniqueConstraint(fields=["hotel"], name="fiscal_config_once")]

    def __str__(self):
        return self.adapter


class FiscalDocument(HotelOwned):
    class Type(models.TextChoices):
        INVOICE = "invoice"
        CREDIT_NOTE = "credit_note"

    class Status(models.TextChoices):
        DRAFT = "draft"  # waiting for someone to record what the certified software issued
        SUBMITTING = "submitting"
        ISSUED = "issued"
        FAILED = "failed"
        UNKNOWN = "unknown"  # sent, no answer: never re-sent blindly
        CREDITED = "credited"
        DISCARDED = "discarded"  # never issued

    folio = models.ForeignKey(
        "payments.Folio", on_delete=models.PROTECT, related_name="fiscal_documents"
    )
    type = models.CharField(max_length=11, choices=Type)
    status = models.CharField(max_length=10, choices=Status)
    adapter = models.CharField(max_length=20, choices=ADAPTERS)
    customer = models.JSONField()
    currency = models.CharField(max_length=3, choices=CURRENCY_CHOICES)
    net = models.DecimalField(max_digits=14, decimal_places=2)
    tax = models.DecimalField(max_digits=14, decimal_places=2)
    gross = models.DecimalField(max_digits=14, decimal_places=2)
    provider_number = models.CharField(max_length=60, blank=True)
    series = models.CharField(max_length=40, blank=True)
    atcud = models.CharField(max_length=80, blank=True)
    qr_payload = models.CharField(max_length=500, blank=True)
    certification_ref = models.CharField(max_length=100, blank=True)
    issued_at = models.DateTimeField(null=True)
    corrects = models.ForeignKey(
        "self", null=True, on_delete=models.PROTECT, related_name="corrections"
    )
    reason = models.CharField(max_length=300, blank=True)
    error = models.CharField(max_length=300, blank=True)
    idempotency_key = models.CharField(max_length=200, unique=True)
    created_by = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name="+"
    )

    class Meta:
        ordering = ["-created_at"]
        constraints = [
            models.UniqueConstraint(
                fields=["hotel", "provider_number"],
                condition=~models.Q(provider_number=""),
                name="fiscal_number_once",
            )
        ]

    def __str__(self):
        return self.provider_number or f"{self.type} {self.status}"


# A document in one of these states holds its charges: they cannot be invoiced again.
HOLDING = (
    FiscalDocument.Status.DRAFT,
    FiscalDocument.Status.SUBMITTING,
    FiscalDocument.Status.ISSUED,
    FiscalDocument.Status.UNKNOWN,
    FiscalDocument.Status.FAILED,
)


class FiscalDocumentLine(HotelOwned):
    document = models.ForeignKey(FiscalDocument, on_delete=models.PROTECT, related_name="lines")
    folio_charge = models.ForeignKey(
        "payments.FolioCharge", on_delete=models.PROTECT, related_name="fiscal_lines"
    )
    description = models.CharField(max_length=200)
    quantity = models.IntegerField()
    unit_price = models.DecimalField(max_digits=14, decimal_places=2)
    net = models.DecimalField(max_digits=14, decimal_places=2)
    tax = models.DecimalField(max_digits=14, decimal_places=2)
    gross = models.DecimalField(max_digits=14, decimal_places=2)
    tax_code = models.CharField(max_length=20, blank=True)
    tax_rate = models.DecimalField(max_digits=7, decimal_places=4)
    exemption_reason = models.CharField(max_length=200, blank=True)

    class Meta:
        ordering = ["created_at", "id"]

    def __str__(self):
        return self.description


class FiscalSubmission(HotelOwned):
    """What was sent and what came back. Append-only."""

    document = models.ForeignKey(
        FiscalDocument, on_delete=models.PROTECT, related_name="submissions"
    )
    attempt = models.PositiveSmallIntegerField()
    request_hash = models.CharField(max_length=64)
    status = models.CharField(max_length=10)
    response = models.JSONField(default=dict, blank=True)
    error = models.CharField(max_length=300, blank=True)

    class Meta:
        ordering = ["attempt"]

    def __str__(self):
        return f"{self.document_id} #{self.attempt}"
