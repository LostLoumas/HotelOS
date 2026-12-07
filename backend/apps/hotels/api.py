from drf_spectacular.utils import extend_schema
from rest_framework import generics
from rest_framework.response import Response
from rest_framework.throttling import ScopedRateThrottle
from rest_framework.views import APIView

from apps.core.errors import DomainError
from apps.core.views import PublicAPIView

from . import services
from .models import ExchangeRate, Hotel, HotelSettings
from .serializers import (
    ExchangeRateSerializer,
    HotelSerializer,
    HotelSettingsSerializer,
    LocalesSerializer,
    PublicHotelSerializer,
    SetupSerializer,
    SetupStatusSerializer,
)


def _public_hotel() -> Hotel:
    # Version 1 serves exactly one hotel.
    hotel = Hotel.objects.exclude(country_code="").order_by("id").first()
    if not hotel:
        raise DomainError("hotel_not_configured", "The hotel is not configured.", status=404)
    return hotel


class PublicHotelView(PublicAPIView):
    throttle_classes = [ScopedRateThrottle]
    throttle_scope = "public"

    @extend_schema(responses=PublicHotelSerializer)
    def get(self, request):
        return Response(PublicHotelSerializer(_public_hotel()).data)


class PublicLocalesView(PublicAPIView):
    @extend_schema(responses=LocalesSerializer)
    def get(self, request):
        hotel = _public_hotel()
        return Response(
            {"default": hotel.default_locale, "enabled": hotel.settings.enabled_locales}
        )


class SetupStatusView(APIView):
    required_permissions = {"GET": "hotel.setup"}

    @extend_schema(responses=SetupStatusSerializer)
    def get(self, request):
        return Response({"configured": request.user.hotel.is_configured})


class SetupView(APIView):
    required_permissions = {"POST": "hotel.setup"}

    @extend_schema(request=SetupSerializer, responses={201: HotelSerializer})
    def post(self, request):
        serializer = SetupSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        hotel = services.run_setup(request.user.hotel_id, serializer.validated_data, request.user)
        return Response(HotelSerializer(hotel).data, status=201)


class HotelView(APIView):
    required_permissions = {"GET": "hotel.view", "PATCH": "hotel.configure"}

    @extend_schema(responses=HotelSerializer)
    def get(self, request):
        return Response(HotelSerializer(request.user.hotel).data)

    @extend_schema(request=HotelSerializer, responses=HotelSerializer)
    def patch(self, request):
        serializer = HotelSerializer(data=request.data, partial=True)
        serializer.is_valid(raise_exception=True)
        hotel = services.update_hotel(
            request.user.hotel_id, serializer.validated_data, request.user
        )
        return Response(HotelSerializer(hotel).data)


class HotelSettingsView(APIView):
    required_permissions = {"GET": "hotel.view", "PATCH": "hotel.configure"}

    @extend_schema(responses=HotelSettingsSerializer)
    def get(self, request):
        settings = HotelSettings.objects.get(hotel_id=request.user.hotel_id)
        return Response(HotelSettingsSerializer(settings).data)

    @extend_schema(request=HotelSettingsSerializer, responses=HotelSettingsSerializer)
    def patch(self, request):
        serializer = HotelSettingsSerializer(data=request.data, partial=True)
        serializer.is_valid(raise_exception=True)
        settings = services.update_settings(
            request.user.hotel_id, serializer.validated_data, request.user
        )
        return Response(HotelSettingsSerializer(settings).data)


class ExchangeRateList(generics.ListCreateAPIView):
    serializer_class = ExchangeRateSerializer
    required_permissions = {"GET": "finance.view", "POST": "finance.configure"}

    def get_queryset(self):
        if getattr(self, "swagger_fake_view", False):
            return ExchangeRate.objects.none()
        return ExchangeRate.objects.filter(hotel_id=self.request.user.hotel_id)

    def perform_create(self, serializer):
        serializer.instance = services.add_exchange_rate(
            self.request.user.hotel_id, serializer.validated_data, self.request.user
        )
