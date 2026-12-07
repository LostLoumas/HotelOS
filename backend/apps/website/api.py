from django.db import transaction
from django.shortcuts import get_object_or_404
from drf_spectacular.utils import extend_schema
from rest_framework import serializers
from rest_framework.parsers import JSONParser, MultiPartParser
from rest_framework.response import Response
from rest_framework.views import APIView

from apps.audit import crud
from apps.audit import services as audit
from apps.availability.services import business_date
from apps.core.api import HotelModelSerializer
from apps.core.views import PublicAPIView
from apps.hotels.api import public_hotel
from apps.hotels.serializers import AddressSerializer
from apps.localization.fields import I18nField, LongI18nField
from apps.rooms.api import AmenitySerializer, clean_image
from apps.rooms.models import Amenity

from . import services
from .models import GalleryPhoto, SiteContent, Testimonial


class SiteContentSerializer(serializers.ModelSerializer):
    tagline = I18nField(required=False)
    description = I18nField(required=False)
    dining = I18nField(required=False)
    location = I18nField(required=False)
    privacy_policy = LongI18nField(required=False)
    terms = LongI18nField(required=False)
    transfer_days = serializers.IntegerField(min_value=1, max_value=30, required=False)
    bank_details = serializers.CharField(max_length=1000, required=False, allow_blank=True)

    class Meta:
        model = SiteContent
        exclude = ["id", "hotel", "created_at", "updated_at"]


class SitePhotoSerializer(serializers.ModelSerializer):
    url = serializers.CharField(source="image.url", read_only=True)
    alt = I18nField(required=False)

    class Meta:
        model = GalleryPhoto
        fields = ["id", "url", "alt", "sort_order", "is_hero"]


class TestimonialSerializer(HotelModelSerializer):
    quote = I18nField()

    class Meta:
        model = Testimonial
        fields = ["id", "quote", "author", "source", "sort_order", "is_published"]


class ChecklistItemSerializer(serializers.Serializer):
    code = serializers.CharField()
    ok = serializers.BooleanField()


class GoLiveSerializer(serializers.Serializer):
    live = serializers.BooleanField()
    items = ChecklistItemSerializer(many=True, read_only=True)


class SiteView(APIView):
    required_permissions = {"GET": "hotel.view", "PATCH": "hotel.configure"}

    @extend_schema(responses=SiteContentSerializer)
    def get(self, request):
        return Response(SiteContentSerializer(services.content_for(request.user.hotel)).data)

    @extend_schema(request=SiteContentSerializer, responses=SiteContentSerializer)
    @transaction.atomic
    def patch(self, request):
        content = services.content_for(request.user.hotel)
        serializer = SiteContentSerializer(content, data=request.data, partial=True)
        serializer.is_valid(raise_exception=True)
        changed = list(serializer.validated_data)
        serializer.save()
        audit.record(
            "website.updated",
            actor=request.user,
            hotel_id=content.hotel_id,
            obj=content,
            changes={"fields": changed},
        )
        return Response(serializer.data)


class SitePhotoUploadSerializer(serializers.Serializer):
    image = serializers.FileField()
    is_hero = serializers.BooleanField(required=False)


class SitePhotoList(APIView):
    parser_classes = [JSONParser, MultiPartParser]
    required_permissions = {"GET": "hotel.view", "POST": "hotel.configure"}

    @extend_schema(responses=SitePhotoSerializer(many=True))
    def get(self, request):
        photos = GalleryPhoto.objects.filter(hotel_id=request.user.hotel_id)
        return Response(SitePhotoSerializer(photos, many=True).data)

    @extend_schema(
        request={"multipart/form-data": SitePhotoUploadSerializer},
        responses={201: SitePhotoSerializer},
    )
    @transaction.atomic
    def post(self, request):
        serializer = SitePhotoUploadSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        photo = GalleryPhoto.objects.create(
            hotel_id=request.user.hotel_id,
            image=clean_image(serializer.validated_data["image"]),
            is_hero=serializer.validated_data.get("is_hero", False),
        )
        audit.record("galleryphoto.created", actor=request.user, hotel_id=photo.hotel_id, obj=photo)
        return Response(SitePhotoSerializer(photo).data, status=201)


class SitePhotoDetail(APIView):
    required_permissions = {"DELETE": "hotel.configure"}

    @extend_schema(responses={204: None})
    @transaction.atomic
    def delete(self, request, pk):
        photo = get_object_or_404(GalleryPhoto, pk=pk, hotel_id=request.user.hotel_id)
        audit.record("galleryphoto.deleted", actor=request.user, hotel_id=photo.hotel_id, obj=photo)
        photo.image.delete(save=False)
        photo.delete()
        return Response(status=204)


class TestimonialList(crud.HotelList):
    queryset = Testimonial.objects.all()
    serializer_class = TestimonialSerializer
    required_permissions = {"GET": "hotel.view", "POST": "hotel.configure"}


class TestimonialDetail(crud.HotelDetail):
    queryset = Testimonial.objects.all()
    serializer_class = TestimonialSerializer
    required_permissions = {
        "GET": "hotel.view",
        "PATCH": "hotel.configure",
        "DELETE": "hotel.configure",
    }


class GoLiveView(APIView):
    required_permissions = {"GET": "hotel.view", "POST": "hotel.configure"}

    def _state(self, hotel):
        return Response({"live": hotel.status == "live", "items": services.checklist(hotel)})

    @extend_schema(responses=GoLiveSerializer)
    def get(self, request):
        return self._state(request.user.hotel)

    @extend_schema(request=GoLiveSerializer, responses=GoLiveSerializer)
    def post(self, request):
        serializer = GoLiveSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        hotel = services.set_live(
            request.user.hotel_id, serializer.validated_data["live"], request.user
        )
        return self._state(hotel)


class PublicSiteSerializer(serializers.Serializer):
    name = serializers.CharField()
    country_code = serializers.CharField()
    address = AddressSerializer()
    phone = serializers.CharField()
    email = serializers.CharField()
    default_currency = serializers.CharField()
    enabled_locales = serializers.ListField(child=serializers.CharField())
    today = serializers.DateField()
    booking_open = serializers.BooleanField()
    prices_include_tax = serializers.BooleanField()
    check_in_time = serializers.TimeField(format="%H:%M")
    check_out_time = serializers.TimeField(format="%H:%M")
    tagline = serializers.JSONField()
    description = serializers.JSONField()
    dining = serializers.JSONField()
    location = serializers.JSONField()
    map_url = serializers.CharField(allow_blank=True)
    privacy_policy = serializers.JSONField()
    terms = serializers.JSONField()
    photos = SitePhotoSerializer(many=True)
    testimonials = TestimonialSerializer(many=True)
    amenities = AmenitySerializer(many=True)


class PublicSiteView(PublicAPIView):
    """Everything the public pages need about the hotel. Bank details are never here."""

    @extend_schema(responses=PublicSiteSerializer)
    def get(self, request):
        hotel = public_hotel()
        content = services.content_for(hotel)
        options = hotel.settings
        data = {
            "name": hotel.name,
            "country_code": hotel.country_code,
            "address": hotel.address,
            "phone": hotel.phone,
            "email": hotel.email,
            "default_currency": hotel.default_currency,
            "enabled_locales": options.enabled_locales,
            "today": business_date(hotel),
            "booking_open": hotel.status == "live",
            "prices_include_tax": options.prices_include_tax,
            "check_in_time": options.check_in_time,
            "check_out_time": options.check_out_time,
            "tagline": content.tagline,
            "description": content.description,
            "dining": content.dining,
            "location": content.location,
            "map_url": content.map_url,
            "privacy_policy": content.privacy_policy,
            "terms": content.terms,
            "photos": GalleryPhoto.objects.filter(hotel=hotel),
            "testimonials": Testimonial.objects.filter(hotel=hotel, is_published=True),
            "amenities": Amenity.objects.filter(
                hotel=hotel, categories__is_published=True
            ).distinct(),
        }
        return Response(PublicSiteSerializer(data).data)
