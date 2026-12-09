import json
from decimal import Decimal

from django.conf import settings
from django.db.models import Sum
from django.http import Http404
from django.shortcuts import get_object_or_404
from drf_spectacular.utils import OpenApiParameter, extend_schema
from rest_framework import generics, serializers
from rest_framework.response import Response
from rest_framework.views import APIView

from apps.audit import services as audit
from apps.core.money import CURRENCY_CHOICES
from apps.core.views import PublicAPIView

from . import providers, reconciliation, services
from .models import (
    ONLINE_METHODS,
    Folio,
    FolioCharge,
    Method,
    Payment,
    ProviderAccount,
    ReconciliationBatch,
    ReconciliationLine,
    Refund,
)
from .providers.fake import SIGNATURE_HEADER, sign

MAX_BODY = 1_000_000


def _valid(serializer_class, request, **kwargs) -> dict:
    serializer = serializer_class(data=request.data, **kwargs)
    serializer.is_valid(raise_exception=True)
    return serializer.validated_data


class FolioChargeSerializer(serializers.ModelSerializer):
    description = serializers.JSONField()
    reversed = serializers.SerializerMethodField()

    class Meta:
        model = FolioCharge
        fields = [
            "id",
            "type",
            "description",
            "service_date",
            "quantity",
            "unit_price",
            "net",
            "tax",
            "gross",
            "reverses",
            "reversed",
        ]

    def get_reversed(self, charge) -> bool:
        return hasattr(charge, "reversal")


class RefundSerializer(serializers.ModelSerializer):
    requested_by_name = serializers.CharField(source="requested_by.full_name")
    approved_by_name = serializers.CharField(
        source="approved_by.full_name", default=None, allow_null=True
    )
    reservation_reference = serializers.CharField(source="payment.folio.reservation.reference")

    class Meta:
        model = Refund
        fields = [
            "id",
            "payment",
            "reservation_reference",
            "currency",
            "amount",
            "status",
            "reason",
            "reference",
            "requested_by",
            "requested_by_name",
            "approved_by_name",
            "created_at",
        ]


class PaymentSerializer(serializers.ModelSerializer):
    reservation = serializers.UUIDField(source="folio.reservation_id")
    reservation_reference = serializers.CharField(source="folio.reservation.reference")
    provider = serializers.SerializerMethodField()
    instructions = serializers.JSONField()
    refunds = RefundSerializer(many=True)

    class Meta:
        model = Payment
        fields = [
            "id",
            "folio",
            "reservation",
            "reservation_reference",
            "currency",
            "amount",
            "method",
            "provider",
            "purpose",
            "status",
            "reference",
            "provider_ref",
            "instructions",
            "attention",
            "paid_at",
            "created_at",
            "refunds",
        ]

    def get_provider(self, payment) -> str:
        return payment.provider_account.provider if payment.provider_account else "offline"


class FolioSerializer(serializers.ModelSerializer):
    reservation_reference = serializers.CharField(source="reservation.reference")
    charges = FolioChargeSerializer(many=True)
    payments = PaymentSerializer(many=True)
    charged = serializers.SerializerMethodField()
    paid = serializers.SerializerMethodField()
    refunded = serializers.SerializerMethodField()
    balance = serializers.SerializerMethodField()
    payment_status = serializers.SerializerMethodField()

    class Meta:
        model = Folio
        fields = [
            "id",
            "reservation",
            "reservation_reference",
            "currency",
            "status",
            "charges",
            "payments",
            "charged",
            "paid",
            "refunded",
            "balance",
            "payment_status",
        ]

    def get_charged(self, folio) -> str:
        return f"{services.charged(folio):.2f}"

    def get_paid(self, folio) -> str:
        return f"{services.received(folio):.2f}"

    def get_refunded(self, folio) -> str:
        return f"{services.refunded(folio):.2f}"

    def get_balance(self, folio) -> str:
        return f"{services.balance(folio):.2f}"

    def get_payment_status(self, folio) -> str:
        return services.payment_status(folio)


class FolioView(APIView):
    required_permissions = {"GET": "payments.view"}

    @extend_schema(responses=FolioSerializer)
    def get(self, request, pk):
        folio = get_object_or_404(Folio, pk=pk, hotel_id=request.user.hotel_id)
        return Response(FolioSerializer(folio).data)


class ReasonSerializer(serializers.Serializer):
    reason = serializers.CharField(max_length=300)


class ChargeReverse(APIView):
    required_permissions = {"POST": "charges.reverse"}

    @extend_schema(request=ReasonSerializer, responses={201: FolioChargeSerializer})
    def post(self, request, pk):
        data = _valid(ReasonSerializer, request)
        reversal = services.reverse_charge(request.user.hotel_id, pk, data["reason"], request.user)
        return Response(FolioChargeSerializer(reversal).data, status=201)


# ---- payments and refunds -------------------------------------------------------------------


def _payments(hotel_id):
    return (
        Payment.objects.filter(hotel_id=hotel_id)
        .select_related("folio__reservation", "provider_account")
        .prefetch_related("refunds__requested_by", "refunds__approved_by")
    )


def _payment(request, pk) -> Response:
    payment = get_object_or_404(_payments(request.user.hotel_id), pk=pk)
    return Response(PaymentSerializer(payment).data)


class PaymentFilterSerializer(serializers.Serializer):
    status = serializers.ChoiceField(choices=Payment.Status, required=False)
    method = serializers.ChoiceField(choices=Method, required=False)
    currency = serializers.ChoiceField(choices=CURRENCY_CHOICES, required=False)
    attention = serializers.BooleanField(required=False)


class PaymentList(generics.ListAPIView):
    serializer_class = PaymentSerializer
    required_permissions = {"GET": "payments.view"}

    @extend_schema(parameters=[PaymentFilterSerializer])
    def get(self, request, *args, **kwargs):
        return super().get(request, *args, **kwargs)

    def get_queryset(self):
        if getattr(self, "swagger_fake_view", False):
            return Payment.objects.none()
        query = PaymentFilterSerializer(data=self.request.query_params.dict())
        query.is_valid(raise_exception=True)
        filters = dict(query.validated_data)
        attention = filters.pop("attention", False)
        queryset = _payments(self.request.user.hotel_id).filter(**filters)
        return queryset.exclude(attention="") if attention else queryset


class PaymentDetail(APIView):
    required_permissions = {"GET": "payments.view"}

    @extend_schema(responses=PaymentSerializer)
    def get(self, request, pk):
        return _payment(request, pk)


class ConfirmSerializer(serializers.Serializer):
    received = serializers.BooleanField()
    reference = serializers.CharField(max_length=100, required=False, allow_blank=True)


class ConfirmOffline(APIView):
    required_permissions = {"POST": "payments.confirm_offline"}

    @extend_schema(request=ConfirmSerializer, responses=PaymentSerializer)
    def post(self, request, pk):
        data = _valid(ConfirmSerializer, request)
        services.confirm_offline(
            request.user.hotel_id,
            pk,
            request.user,
            received_money=data["received"],
            reference=data.get("reference", ""),
        )
        return _payment(request, pk)


class ResolveNoteSerializer(serializers.Serializer):
    note = serializers.CharField(max_length=300)


class ResolveAttention(APIView):
    required_permissions = {"POST": "payments.refund"}

    @extend_schema(request=ResolveNoteSerializer, responses=PaymentSerializer)
    def post(self, request, pk):
        note = _valid(ResolveNoteSerializer, request)["note"]
        services.resolve_attention(request.user.hotel_id, pk, note, request.user)
        return _payment(request, pk)


class RefundRequestSerializer(serializers.Serializer):
    amount = serializers.DecimalField(max_digits=14, decimal_places=2)
    reason = serializers.CharField(max_length=300)
    reference = serializers.CharField(max_length=100, required=False, allow_blank=True)


class PaymentRefunds(APIView):
    required_permissions = {"POST": "payments.refund"}

    @extend_schema(
        parameters=[OpenApiParameter("Idempotency-Key", str, "header", required=True)],
        request=RefundRequestSerializer,
        responses={201: PaymentSerializer},
    )
    def post(self, request, pk):
        data = _valid(RefundRequestSerializer, request)
        services.request_refund(
            request.user.hotel_id,
            pk,
            key=request.headers.get("Idempotency-Key", ""),
            actor=request.user,
            **data,
        )
        response = _payment(request, pk)
        response.status_code = 201
        return response


class RefundList(generics.ListAPIView):
    """Refunds waiting for a second person first of all."""

    serializer_class = RefundSerializer
    required_permissions = {"GET": "payments.view"}

    def get_queryset(self):
        if getattr(self, "swagger_fake_view", False):
            return Refund.objects.none()
        queryset = Refund.objects.filter(hotel_id=self.request.user.hotel_id).select_related(
            "payment__folio__reservation", "requested_by", "approved_by"
        )
        if status := self.request.query_params.get("status"):
            queryset = queryset.filter(status=status)
        return queryset


class DecisionSerializer(serializers.Serializer):
    approve = serializers.BooleanField()


class RefundApprove(APIView):
    required_permissions = {"POST": "payments.refund_approve"}

    @extend_schema(request=DecisionSerializer, responses=RefundSerializer)
    def post(self, request, pk):
        data = _valid(DecisionSerializer, request)
        refund = services.decide_refund(
            request.user.hotel_id, pk, request.user, approve=data["approve"]
        )
        return Response(RefundSerializer(refund).data)


# ---- configuration --------------------------------------------------------------------------


class ProviderSerializer(serializers.Serializer):
    provider = serializers.CharField()
    supported_methods = serializers.ListField(child=serializers.CharField())
    currencies = serializers.ListField(child=serializers.CharField())
    credential_fields = serializers.ListField(child=serializers.CharField())
    configured_fields = serializers.ListField(child=serializers.CharField())
    method_types = serializers.ListField(child=serializers.CharField())
    mode = serializers.CharField()
    is_active = serializers.BooleanField()
    webhook_path = serializers.CharField(allow_blank=True)


def _provider(key, cls, account) -> dict:
    stored = json.loads(account.credentials or "{}") if account else {}
    return {
        "provider": key,
        "supported_methods": sorted(cls.methods),
        "currencies": sorted(cls.currencies),
        "credential_fields": cls.credential_fields,
        # Which keys are stored, never their values.
        "configured_fields": [name for name in cls.credential_fields if stored.get(name)],
        "method_types": account.method_types if account else [],
        "mode": account.mode if account else "sandbox",
        "is_active": bool(account and account.is_active),
        "webhook_path": f"/api/v1/webhooks/payments/{key}/{account.id}" if account else "",
    }


class ProviderList(APIView):
    required_permissions = {"GET": "payments.configure"}

    @extend_schema(responses=ProviderSerializer(many=True))
    def get(self, request):
        hotel = request.user.hotel
        accounts = {a.provider: a for a in ProviderAccount.objects.filter(hotel=hotel)}
        classes = providers.available(hotel.country_code)
        return Response(
            ProviderSerializer(
                [_provider(k, c, accounts.get(k)) for k, c in classes.items()], many=True
            ).data
        )


class ProviderUpdateSerializer(serializers.Serializer):
    method_types = serializers.ListField(
        child=serializers.ChoiceField(choices=ONLINE_METHODS), required=False
    )
    mode = serializers.ChoiceField(choices=ProviderAccount.Mode, required=False)
    is_active = serializers.BooleanField(required=False)
    credentials = serializers.DictField(
        child=serializers.CharField(max_length=300, allow_blank=True),
        required=False,
        write_only=True,
    )


class ProviderDetail(APIView):
    required_permissions = {"PATCH": "payments.configure"}

    @extend_schema(request=ProviderUpdateSerializer, responses=ProviderSerializer)
    def patch(self, request, provider):
        data = _valid(ProviderUpdateSerializer, request)
        hotel = request.user.hotel
        account = services.save_account(hotel, provider, data, request.user)
        cls = providers.available(hotel.country_code)[provider]
        return Response(ProviderSerializer(_provider(provider, cls, account)).data)


class PaymentSettingsSerializer(serializers.Serializer):
    refund_approval_above = serializers.DictField(
        child=serializers.CharField(allow_blank=True), help_text="Amount per currency"
    )

    def validate_refund_approval_above(self, value):
        amount = serializers.DecimalField(max_digits=14, decimal_places=2, min_value=Decimal(0))
        currencies = dict(CURRENCY_CHOICES)
        cleaned = {}
        for currency, limit in value.items():
            if currency not in currencies:
                raise serializers.ValidationError("unknown currency")
            if limit.strip():
                cleaned[currency] = str(amount.run_validation(limit))
        return cleaned


class PaymentSettingsView(APIView):
    required_permissions = {"GET": "finance.view", "PATCH": "finance.configure"}

    @extend_schema(responses=PaymentSettingsSerializer)
    def get(self, request):
        return Response(
            PaymentSettingsSerializer(services.settings_for(request.user.hotel_id)).data
        )

    @extend_schema(request=PaymentSettingsSerializer, responses=PaymentSettingsSerializer)
    def patch(self, request):
        data = _valid(PaymentSettingsSerializer, request)
        record = services.settings_for(request.user.hotel_id)
        before = record.refund_approval_above
        record.refund_approval_above = data["refund_approval_above"]
        record.save()
        audit.record(
            "payment_settings.changed",
            actor=request.user,
            hotel_id=record.hotel_id,
            obj=record,
            changes={"from": before, "to": record.refund_approval_above},
        )
        return Response(PaymentSettingsSerializer(record).data)


# ---- reconciliation -------------------------------------------------------------------------


class ReconciliationLineSerializer(serializers.ModelSerializer):
    reservation_reference = serializers.CharField(
        source="payment.folio.reservation.reference", default=None, allow_null=True
    )

    class Meta:
        model = ReconciliationLine
        fields = [
            "id",
            "external_ref",
            "amount",
            "fee",
            "status",
            "payment",
            "reservation_reference",
        ]


class BatchSerializer(serializers.ModelSerializer):
    provider = serializers.CharField(
        source="provider_account.provider", default=None, allow_null=True
    )
    matched = serializers.SerializerMethodField()
    exceptions = serializers.SerializerMethodField()
    fees = serializers.SerializerMethodField()

    class Meta:
        model = ReconciliationBatch
        fields = [
            "id",
            "label",
            "currency",
            "provider",
            "created_at",
            "matched",
            "exceptions",
            "fees",
        ]

    def get_matched(self, batch) -> int:
        return batch.lines.filter(status="matched").count()

    def get_exceptions(self, batch) -> int:
        return batch.lines.exclude(status="matched").count()

    def get_fees(self, batch) -> str:
        return f"{batch.lines.aggregate(t=Sum('fee'))['t'] or Decimal(0):.2f}"


class BatchDetailSerializer(BatchSerializer):
    lines = ReconciliationLineSerializer(many=True)
    unsettled = serializers.SerializerMethodField()

    class Meta(BatchSerializer.Meta):
        fields = [*BatchSerializer.Meta.fields, "lines", "unsettled"]

    @extend_schema(responses=PaymentSerializer(many=True))
    def get_unsettled(self, batch) -> list:
        """Money we recorded from this source that no statement shows yet."""
        queryset = reconciliation.candidates(batch.hotel_id, batch.provider_account, batch.currency)
        return PaymentSerializer(
            queryset.select_related("folio__reservation")[:100], many=True
        ).data


class StatementSerializer(serializers.Serializer):
    provider = serializers.CharField(required=False, allow_blank=True)
    currency = serializers.ChoiceField(choices=CURRENCY_CHOICES)
    label = serializers.CharField(max_length=200)
    csv = serializers.CharField(max_length=MAX_BODY)


class ReconciliationList(APIView):
    required_permissions = {"GET": "payments.reconcile", "POST": "payments.reconcile"}

    @extend_schema(operation_id="reconciliations_list", responses=BatchSerializer(many=True))
    def get(self, request):
        batches = ReconciliationBatch.objects.filter(hotel_id=request.user.hotel_id)
        return Response(BatchSerializer(batches[:50], many=True).data)

    @extend_schema(request=StatementSerializer, responses={201: BatchDetailSerializer})
    def post(self, request):
        data = _valid(StatementSerializer, request)
        account_id = None
        if data.get("provider"):
            account_id = get_object_or_404(
                ProviderAccount, hotel_id=request.user.hotel_id, provider=data["provider"]
            ).id
        batch = reconciliation.import_statement(
            request.user.hotel_id,
            account_id=account_id,
            currency=data["currency"],
            label=data["label"],
            text=data["csv"],
            actor=request.user,
        )
        return Response(BatchDetailSerializer(batch).data, status=201)


class ReconciliationSources(APIView):
    """Providers a statement can come from. Without one, it is the bank's."""

    required_permissions = {"GET": "payments.reconcile"}

    @extend_schema(responses=serializers.ListSerializer(child=serializers.CharField()))
    def get(self, request):
        accounts = ProviderAccount.objects.filter(hotel_id=request.user.hotel_id)
        return Response([a.provider for a in accounts])


class ReconciliationDetail(APIView):
    required_permissions = {"GET": "payments.reconcile"}

    @extend_schema(responses=BatchDetailSerializer)
    def get(self, request, pk):
        batch = get_object_or_404(ReconciliationBatch, pk=pk, hotel_id=request.user.hotel_id)
        return Response(BatchDetailSerializer(batch).data)


class MatchSerializer(serializers.Serializer):
    line = serializers.UUIDField()
    payment = serializers.UUIDField()


class ReconciliationMatch(APIView):
    required_permissions = {"POST": "payments.reconcile"}

    @extend_schema(request=MatchSerializer, responses=BatchDetailSerializer)
    def post(self, request, pk):
        data = _valid(MatchSerializer, request)
        batch = reconciliation.match(
            request.user.hotel_id, pk, data["line"], data["payment"], request.user
        )
        return Response(BatchDetailSerializer(batch).data)


# ---- callbacks ------------------------------------------------------------------------------


class Webhook(PublicAPIView):
    """Called by providers. The signature over the raw body is the only credential."""

    @extend_schema(request=None, responses={200: None})
    def post(self, request, provider, account):
        body = request._request.body
        services.receive_webhook(provider, account, request.headers, body[:MAX_BODY])
        return Response(status=200)


class FakeOutcomeSerializer(serializers.Serializer):
    outcome = serializers.ChoiceField(choices=["paid", "failed", "processing", "expired"])


class FakeOutcome(PublicAPIView):
    """The test gateway's buttons. Exists only where the test gateway is allowed."""

    @extend_schema(request=FakeOutcomeSerializer, responses={204: None})
    def post(self, request, pk):
        if not settings.PAYMENTS_ALLOW_FAKE:
            raise Http404
        payment = get_object_or_404(
            Payment.objects.select_related("provider_account__hotel"),
            pk=pk,
            provider_account__provider="fake",
        )
        outcome = _valid(FakeOutcomeSerializer, request)["outcome"]
        payment.instructions = {**payment.instructions, "fake_outcome": outcome}
        payment.save(update_fields=["instructions", "updated_at"])
        # Delivered like any provider's callback: signed, then verified.
        account = payment.provider_account
        body = json.dumps(
            {
                "id": f"{payment.provider_ref}:{outcome}",
                "type": f"payment.{outcome}",
                "kind": "payment",
                "ref": payment.provider_ref,
            }
        ).encode()
        secret = json.loads(account.credentials)["webhook_secret"]
        services.receive_webhook("fake", account.id, {SIGNATURE_HEADER: sign(secret, body)}, body)
        return Response(status=204)
