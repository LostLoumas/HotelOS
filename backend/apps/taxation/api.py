from django.db import transaction
from django.shortcuts import get_object_or_404
from django.utils import timezone
from drf_spectacular.utils import extend_schema
from rest_framework import serializers
from rest_framework.response import Response
from rest_framework.views import APIView

from apps.audit import crud
from apps.audit import services as audit
from apps.core.api import HotelModelSerializer
from apps.core.errors import DomainError
from apps.localization.fields import I18nField

from . import services
from .models import TaxCategory, TaxJurisdiction, TaxRate, TouristTaxRule


class JurisdictionSerializer(HotelModelSerializer):
    class Meta:
        model = TaxJurisdiction
        fields = ["id", "country_code", "municipality"]


class TaxCategorySerializer(HotelModelSerializer):
    name = I18nField()

    class Meta:
        model = TaxCategory
        fields = ["id", "code", "name"]


class _VerifiableSerializer(HotelModelSerializer):
    verified = serializers.SerializerMethodField()

    def get_verified(self, obj) -> bool:
        return obj.verified_at is not None

    def validate(self, data):
        # Signed-off figures are history: the only permitted change is ending the period.
        if self.instance and self.instance.verified_at and set(data) - {"valid_to"}:
            raise DomainError(
                "verified_locked", "End this row and add a new one instead.", status=409
            )
        start = data.get("valid_from", getattr(self.instance, "valid_from", None))
        end = data.get("valid_to", getattr(self.instance, "valid_to", None))
        if end and start and end < start:
            raise serializers.ValidationError({"valid_to": "before_start"})
        return data


class TaxRateSerializer(_VerifiableSerializer):
    class Meta:
        model = TaxRate
        fields = [
            "id",
            "jurisdiction",
            "category",
            "tax_code",
            "rate",
            "exemption_reason",
            "valid_from",
            "valid_to",
            "note",
            "verified",
        ]


class TouristRuleSerializer(_VerifiableSerializer):
    months = serializers.ListField(
        child=serializers.IntegerField(min_value=1, max_value=12), required=False
    )

    class Meta:
        model = TouristTaxRule
        fields = [
            "id",
            "jurisdiction",
            "basis",
            "amount",
            "currency",
            "max_nights",
            "min_age",
            "months",
            "vat_category",
            "valid_from",
            "valid_to",
            "note",
            "verified",
        ]


VIEW = {"GET": "tax.view", "POST": "tax.configure"}
EDIT = {"GET": "tax.view", "PATCH": "tax.configure", "DELETE": "tax.configure"}


class _Seeded(crud.HotelList):
    def get_queryset(self):
        if not getattr(self, "swagger_fake_view", False):
            services.ensure_defaults(self.request.user.hotel)
        return super().get_queryset()


class JurisdictionList(_Seeded):
    queryset = TaxJurisdiction.objects.all()
    serializer_class = JurisdictionSerializer
    required_permissions = VIEW


class TaxCategoryList(_Seeded):
    queryset = TaxCategory.objects.all()
    serializer_class = TaxCategorySerializer
    required_permissions = VIEW


class TaxRateList(crud.HotelList):
    queryset = TaxRate.objects.all()
    serializer_class = TaxRateSerializer
    required_permissions = VIEW


class TouristRuleList(crud.HotelList):
    queryset = TouristTaxRule.objects.all()
    serializer_class = TouristRuleSerializer
    required_permissions = VIEW


class _UnverifiedDelete(crud.HotelDetail):
    def perform_destroy(self, instance):
        if instance.verified_at:
            raise DomainError(
                "verified_locked", "End this row and add a new one instead.", status=409
            )
        super().perform_destroy(instance)


class TaxRateDetail(_UnverifiedDelete):
    queryset = TaxRate.objects.all()
    serializer_class = TaxRateSerializer
    required_permissions = EDIT


class TouristRuleDetail(_UnverifiedDelete):
    queryset = TouristTaxRule.objects.all()
    serializer_class = TouristRuleSerializer
    required_permissions = EDIT


class _Verify(APIView):
    required_permissions = {"POST": "tax.verify"}
    model = None
    serializer_class = None

    @transaction.atomic
    def post(self, request, pk):
        obj = get_object_or_404(
            self.model.objects.select_for_update(), pk=pk, hotel_id=request.user.hotel_id
        )
        if not obj.verified_at:
            obj.verified_at, obj.verified_by = timezone.now(), request.user
            obj.save(update_fields=["verified_at", "verified_by", "updated_at"])
            audit.record(
                f"{obj._meta.model_name}.verified",
                actor=request.user,
                hotel_id=obj.hotel_id,
                obj=obj,
            )
        return Response(self.serializer_class(obj).data)


class TaxRateVerify(_Verify):
    model, serializer_class = TaxRate, TaxRateSerializer

    @extend_schema(request=None, responses=TaxRateSerializer)
    def post(self, request, pk):
        return super().post(request, pk)


class TouristRuleVerify(_Verify):
    model, serializer_class = TouristTaxRule, TouristRuleSerializer

    @extend_schema(request=None, responses=TouristRuleSerializer)
    def post(self, request, pk):
        return super().post(request, pk)
