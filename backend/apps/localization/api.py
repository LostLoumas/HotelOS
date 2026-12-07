from drf_spectacular.utils import extend_schema
from rest_framework import serializers
from rest_framework.response import Response
from rest_framework.views import APIView

from apps.core.errors import DomainError

from .countries import PROFILES


class CountryProfileSerializer(serializers.Serializer):
    code = serializers.CharField()
    name = serializers.CharField()
    default_currency = serializers.CharField()
    default_locale = serializers.CharField()
    secondary_locales = serializers.ListField(child=serializers.CharField())
    default_timezone = serializers.CharField()
    tax_id_label = serializers.CharField()
    tax_authority = serializers.CharField()
    payment_methods = serializers.ListField(child=serializers.CharField())
    guest_reporting = serializers.CharField(allow_null=True)


class CountryProfileView(APIView):
    required_permissions = {"GET": "hotel.view"}

    @extend_schema(responses=CountryProfileSerializer)
    def get(self, request, code):
        profile = PROFILES.get(code.upper())
        if not profile:
            raise DomainError("country_not_supported", "Unsupported country.", status=404)
        return Response(CountryProfileSerializer(profile).data)
