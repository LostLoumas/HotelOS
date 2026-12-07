import io
import uuid

from django.core.files.base import ContentFile
from django.db import transaction
from django.shortcuts import get_object_or_404
from drf_spectacular.utils import extend_schema
from PIL import Image, ImageOps, UnidentifiedImageError
from rest_framework import serializers
from rest_framework.parsers import MultiPartParser
from rest_framework.response import Response
from rest_framework.views import APIView

from apps.audit import crud
from apps.audit import services as audit
from apps.core.api import HotelModelSerializer
from apps.core.errors import DomainError
from apps.localization.fields import I18nField

from .models import Amenity, CategoryPhoto, Room, RoomCategory

MAX_PHOTO_BYTES = 8 * 1024 * 1024
MAX_PHOTO_SIDE = 2400
# Higher layers add checks here (for example: the room has bookings).
room_change_guards: list = []


class AmenitySerializer(HotelModelSerializer):
    name = I18nField()

    class Meta:
        model = Amenity
        fields = ["id", "code", "name", "icon"]


class PhotoSerializer(serializers.ModelSerializer):
    url = serializers.CharField(source="image.url", read_only=True)
    alt = I18nField(required=False)

    class Meta:
        model = CategoryPhoto
        fields = ["id", "url", "alt", "sort_order"]


class CategorySerializer(HotelModelSerializer):
    name = I18nField()
    description = I18nField(required=False)
    photos = PhotoSerializer(many=True, read_only=True)

    class Meta:
        model = RoomCategory
        fields = [
            "id",
            "code",
            "slug",
            "name",
            "description",
            "max_adults",
            "max_children",
            "max_occupancy",
            "base_occupancy",
            "size_m2",
            "beds",
            "sort_order",
            "is_published",
            "amenities",
            "photos",
        ]

    def validate(self, data):
        def value(field):
            return data.get(field, getattr(self.instance, field, None))

        if value("base_occupancy") > value("max_occupancy"):
            raise serializers.ValidationError({"base_occupancy": "above_max_occupancy"})
        if value("max_adults") > value("max_occupancy"):
            raise serializers.ValidationError({"max_adults": "above_max_occupancy"})
        return data


class RoomSerializer(HotelModelSerializer):
    class Meta:
        model = Room
        fields = [
            "id",
            "number",
            "category",
            "floor",
            "service_state",
            "housekeeping_status",
            "notes",
        ]
        read_only_fields = ["housekeeping_status"]


PERMS = {"GET": "rooms.view", "POST": "rooms.manage"}
DETAIL_PERMS = {"GET": "rooms.view", "PATCH": "rooms.manage", "DELETE": "rooms.manage"}


class AmenityList(crud.HotelList):
    queryset = Amenity.objects.all()
    serializer_class = AmenitySerializer
    required_permissions = PERMS


class AmenityDetail(crud.HotelDetail):
    queryset = Amenity.objects.all()
    serializer_class = AmenitySerializer
    required_permissions = DETAIL_PERMS


class CategoryList(crud.HotelList):
    queryset = RoomCategory.objects.prefetch_related("photos", "amenities")
    serializer_class = CategorySerializer
    required_permissions = PERMS


class CategoryDetail(crud.HotelDetail):
    queryset = RoomCategory.objects.prefetch_related("photos", "amenities")
    serializer_class = CategorySerializer
    required_permissions = DETAIL_PERMS


class RoomList(crud.HotelList):
    queryset = Room.objects.all()
    serializer_class = RoomSerializer
    required_permissions = PERMS


class RoomDetail(crud.HotelDetail):
    queryset = Room.objects.all()
    serializer_class = RoomSerializer
    required_permissions = DETAIL_PERMS

    @transaction.atomic
    def perform_update(self, serializer):
        room = serializer.instance
        RoomCategory.objects.select_for_update().get(pk=room.category_id)
        for guard in room_change_guards:
            guard(room, serializer.validated_data)
        super().perform_update(serializer)


class PhotoUploadSerializer(serializers.Serializer):
    image = serializers.FileField()


def _clean_image(upload) -> ContentFile:
    """Re-encode, so only pixels are stored: no location metadata and no disguised files."""
    if upload.size > MAX_PHOTO_BYTES:
        raise DomainError("photo_too_large", "The photo is larger than 8 MB.")
    try:
        image = Image.open(upload)
        if image.format not in ("JPEG", "PNG", "WEBP"):
            raise DomainError("photo_format", "Use a JPEG, PNG or WebP photo.")
        image = ImageOps.exif_transpose(image).convert("RGB")
    except (UnidentifiedImageError, Image.DecompressionBombError, OSError):
        raise DomainError("photo_format", "Use a JPEG, PNG or WebP photo.") from None
    image.thumbnail((MAX_PHOTO_SIDE, MAX_PHOTO_SIDE))
    buffer = io.BytesIO()
    image.save(buffer, "WEBP", quality=85)
    return ContentFile(buffer.getvalue(), name=f"{uuid.uuid4().hex}.webp")


class PhotoUpload(APIView):
    parser_classes = [MultiPartParser]
    required_permissions = {"POST": "rooms.manage"}

    @extend_schema(
        request={"multipart/form-data": PhotoUploadSerializer}, responses={201: PhotoSerializer}
    )
    def post(self, request, pk):
        category = get_object_or_404(RoomCategory, pk=pk, hotel_id=request.user.hotel_id)
        serializer = PhotoUploadSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        photo = CategoryPhoto.objects.create(
            hotel_id=category.hotel_id,
            category=category,
            image=_clean_image(serializer.validated_data["image"]),
        )
        audit.record(
            "categoryphoto.created", actor=request.user, hotel_id=category.hotel_id, obj=photo
        )
        return Response(PhotoSerializer(photo).data, status=201)


class PhotoDetail(APIView):
    required_permissions = {"DELETE": "rooms.manage"}

    @extend_schema(responses={204: None})
    def delete(self, request, pk):
        photo = get_object_or_404(CategoryPhoto, pk=pk, hotel_id=request.user.hotel_id)
        audit.record(
            "categoryphoto.deleted", actor=request.user, hotel_id=photo.hotel_id, obj=photo
        )
        photo.image.delete(save=False)
        photo.delete()
        return Response(status=204)
