from django.shortcuts import get_object_or_404
from drf_spectacular.utils import OpenApiParameter, extend_schema
from rest_framework import generics, serializers
from rest_framework.response import Response
from rest_framework.views import APIView

from apps.core.errors import DomainError

from . import providers, reports, services
from .models import FiscalDocument, FiscalDocumentLine

KEY_HEADER = OpenApiParameter("Idempotency-Key", str, "header", required=True)


def _valid(serializer_class, data) -> dict:
    serializer = serializer_class(data=data)
    serializer.is_valid(raise_exception=True)
    return serializer.validated_data


class DocumentLineSerializer(serializers.ModelSerializer):
    class Meta:
        model = FiscalDocumentLine
        fields = [
            "id",
            "description",
            "quantity",
            "unit_price",
            "net",
            "tax",
            "gross",
            "tax_code",
            "tax_rate",
            "exemption_reason",
        ]


class DocumentSerializer(serializers.ModelSerializer):
    reservation = serializers.UUIDField(source="folio.reservation_id")
    reservation_reference = serializers.CharField(source="folio.reservation.reference")
    customer = serializers.JSONField()
    lines = DocumentLineSerializer(many=True)

    class Meta:
        model = FiscalDocument
        fields = [
            "id",
            "folio",
            "reservation",
            "reservation_reference",
            "type",
            "status",
            "adapter",
            "customer",
            "currency",
            "net",
            "tax",
            "gross",
            "provider_number",
            "series",
            "atcud",
            "certification_ref",
            "issued_at",
            "corrects",
            "reason",
            "error",
            "created_at",
            "lines",
        ]


def _documents(hotel_id):
    return (
        FiscalDocument.objects.filter(hotel_id=hotel_id)
        .select_related("folio__reservation")
        .prefetch_related("lines")
    )


def _one(request, pk, status=200) -> Response:
    document = get_object_or_404(_documents(request.user.hotel_id), pk=pk)
    return Response(DocumentSerializer(document).data, status=status)


class DocumentList(generics.ListAPIView):
    serializer_class = DocumentSerializer
    required_permissions = {"GET": "invoices.view"}

    @extend_schema(parameters=[OpenApiParameter("folio", str), OpenApiParameter("status", str)])
    def get(self, request, *args, **kwargs):
        return super().get(request, *args, **kwargs)

    def get_queryset(self):
        if getattr(self, "swagger_fake_view", False):
            return FiscalDocument.objects.none()
        queryset = _documents(self.request.user.hotel_id)
        if status := self.request.query_params.get("status"):
            queryset = queryset.filter(status=status)
        if folio := self.request.query_params.get("folio"):
            folio = serializers.UUIDField().to_internal_value(folio)
            queryset = queryset.filter(folio_id=folio)
        return queryset


class DocumentDetail(APIView):
    required_permissions = {"GET": "invoices.view"}

    @extend_schema(responses=DocumentSerializer)
    def get(self, request, pk):
        return _one(request, pk)


class CustomerSerializer(serializers.Serializer):
    name = serializers.CharField(max_length=200, required=False, allow_blank=True)
    nif = serializers.CharField(max_length=20, required=False, allow_blank=True)
    address = serializers.CharField(max_length=300, required=False, allow_blank=True)
    country = serializers.CharField(max_length=2, required=False, allow_blank=True)


class FolioDocuments(APIView):
    required_permissions = {"POST": "invoices.issue"}

    @extend_schema(
        parameters=[KEY_HEADER], request=CustomerSerializer, responses={201: DocumentSerializer}
    )
    def post(self, request, pk):
        document = services.issue(
            request.user.hotel_id,
            pk,
            _valid(CustomerSerializer, request.data),
            request.headers.get("Idempotency-Key", ""),
            request.user,
        )
        return _one(request, document.pk, status=201)


class CreditReasonSerializer(serializers.Serializer):
    reason = serializers.CharField(max_length=300)


class CreditNote(APIView):
    required_permissions = {"POST": "invoices.correct"}

    @extend_schema(
        parameters=[KEY_HEADER], request=CreditReasonSerializer, responses={201: DocumentSerializer}
    )
    def post(self, request, pk):
        document = services.credit_note(
            request.user.hotel_id,
            pk,
            _valid(CreditReasonSerializer, request.data)["reason"],
            request.headers.get("Idempotency-Key", ""),
            request.user,
        )
        return _one(request, document.pk, status=201)


class RecordSerializer(serializers.Serializer):
    provider_number = serializers.CharField(max_length=60)
    series = serializers.CharField(max_length=40, required=False, allow_blank=True)
    atcud = serializers.CharField(max_length=80, required=False, allow_blank=True)
    certification_ref = serializers.CharField(max_length=100, required=False, allow_blank=True)


class Record(APIView):
    required_permissions = {"POST": "invoices.issue"}

    @extend_schema(request=RecordSerializer, responses=DocumentSerializer)
    def post(self, request, pk):
        data = _valid(RecordSerializer, request.data)
        services.record(request.user.hotel_id, pk, data, request.user)
        return _one(request, pk)


class Retry(APIView):
    required_permissions = {"POST": "invoices.issue"}

    @extend_schema(request=None, responses=DocumentSerializer)
    def post(self, request, pk):
        services.retry(request.user.hotel_id, pk, request.user)
        return _one(request, pk)


class Discard(APIView):
    required_permissions = {"POST": "invoices.issue"}

    @extend_schema(request=None, responses=DocumentSerializer)
    def post(self, request, pk):
        services.discard(request.user.hotel_id, pk, request.user)
        return _one(request, pk)


class FiscalProviderSerializer(serializers.Serializer):
    adapter = serializers.CharField(allow_blank=True)
    software_name = serializers.CharField(max_length=100, allow_blank=True, required=False)
    options = serializers.ListField(child=serializers.CharField(), read_only=True)


def _provider(hotel_id) -> dict:
    config = services.config_for(hotel_id)
    return FiscalProviderSerializer(
        {
            "adapter": config.adapter if config else "",
            "software_name": config.software_name if config else "",
            "options": list(providers.available()),
        }
    ).data


class Provider(APIView):
    required_permissions = {"GET": "invoices.configure", "PATCH": "invoices.configure"}

    @extend_schema(responses=FiscalProviderSerializer)
    def get(self, request):
        return Response(_provider(request.user.hotel_id))

    @extend_schema(request=FiscalProviderSerializer, responses=FiscalProviderSerializer)
    def patch(self, request):
        data = _valid(FiscalProviderSerializer, request.data)
        services.set_provider(
            request.user.hotel_id, data["adapter"], data.get("software_name", ""), request.user
        )
        return Response(_provider(request.user.hotel_id))


class PeriodSerializer(serializers.Serializer):
    start = serializers.DateField()
    end = serializers.DateField()

    def validate(self, data):
        if not 0 <= (data["end"] - data["start"]).days <= 366:
            raise serializers.ValidationError("Choose up to one year.")
        return data


class CurrencyReportSerializer(serializers.Serializer):
    currency = serializers.CharField()
    taxes = serializers.JSONField()
    series = serializers.JSONField()
    tourist_tax = serializers.CharField()
    not_invoiced = serializers.CharField()
    folios_without_document = serializers.JSONField()


class Report(APIView):
    required_permissions = {"GET": "finance.view"}

    @extend_schema(parameters=[PeriodSerializer], responses=CurrencyReportSerializer(many=True))
    def get(self, request):
        period = _valid(PeriodSerializer, request.query_params)
        data = reports.build(request.user.hotel_id, period["start"], period["end"])
        return Response(CurrencyReportSerializer(data, many=True).data)


class SaftExport(APIView):
    required_permissions = {"GET": "invoices.export"}

    @extend_schema(responses={200: bytes})
    def get(self, request):
        # SAF-T is produced by certified software. No connected adapter can export it yet.
        raise DomainError(
            "saft_not_supported", "Export SAF-T from your certified invoicing software.", 409
        )
