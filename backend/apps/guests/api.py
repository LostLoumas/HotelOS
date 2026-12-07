from django.db import transaction
from django.db.models import Q
from django.shortcuts import get_object_or_404
from drf_spectacular.utils import extend_schema
from rest_framework import generics, serializers
from rest_framework.response import Response
from rest_framework.views import APIView

from apps.audit import crud
from apps.audit import services as audit
from apps.core.api import HotelModelSerializer
from apps.core.errors import DomainError

from .models import Guest, GuestDocument


class GuestSerializer(HotelModelSerializer):
    class Meta:
        model = Guest
        fields = [
            "id",
            "full_name",
            "email",
            "phone",
            "nationality",
            "residence_country",
            "nif",
            "preferred_locale",
        ]


class GuestDetailSerializer(GuestSerializer):
    """With the fields a guest register asks for."""

    class Meta(GuestSerializer.Meta):
        fields = [
            *GuestSerializer.Meta.fields,
            "surname",
            "given_name",
            "birth_date",
            "birth_place",
            "residence_place",
            "anonymised_at",
        ]
        read_only_fields = ["anonymised_at"]


class GuestList(crud.HotelList):
    queryset = Guest.objects.all()
    serializer_class = GuestSerializer
    required_permissions = {"GET": "guests.view", "POST": "guests.manage"}
    audit_values = False
    pagination_class = generics.ListAPIView.pagination_class

    def get_queryset(self):
        queryset = super().get_queryset()
        if term := getattr(self.request, "query_params", {}).get("q", "").strip():
            queryset = queryset.filter(
                Q(full_name__icontains=term) | Q(email__icontains=term) | Q(phone__icontains=term)
            )
        return queryset


class GuestDetail(crud.HotelEditable):
    queryset = Guest.objects.all()
    serializer_class = GuestDetailSerializer
    required_permissions = {"GET": "guests.view", "PATCH": "guests.manage"}
    audit_values = False


class IdentityDocumentSerializer(serializers.ModelSerializer):
    """The number goes in, and comes out only masked."""

    number = serializers.CharField(max_length=40, write_only=True)
    masked = serializers.SerializerMethodField()

    class Meta:
        model = GuestDocument
        fields = ["id", "type", "number", "masked", "issuing_country", "expires_on"]

    def get_masked(self, document) -> str:
        return "•••" + document.number[-3:]


class RevealedSerializer(serializers.Serializer):
    number = serializers.CharField()


def _guest(request, pk) -> Guest:
    return get_object_or_404(Guest, pk=pk, hotel_id=request.user.hotel_id)


def _document(request, pk, doc) -> GuestDocument:
    return get_object_or_404(GuestDocument, pk=doc, guest_id=pk, hotel_id=request.user.hotel_id)


class DocumentList(APIView):
    required_permissions = {"GET": "guests.documents", "POST": "guests.documents"}

    @extend_schema(responses=IdentityDocumentSerializer(many=True))
    def get(self, request, pk):
        return Response(
            IdentityDocumentSerializer(_guest(request, pk).documents.all(), many=True).data
        )

    @extend_schema(request=IdentityDocumentSerializer, responses={201: IdentityDocumentSerializer})
    @transaction.atomic
    def post(self, request, pk):
        guest = _guest(request, pk)
        if guest.anonymised_at:
            raise DomainError("anonymised", "This guest was anonymised.", status=409)
        serializer = IdentityDocumentSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        document = serializer.save(guest=guest, hotel_id=guest.hotel_id)
        audit.record("guest_document.added", actor=request.user, hotel_id=guest.hotel_id, obj=guest)
        return Response(IdentityDocumentSerializer(document).data, status=201)


class DocumentDetail(APIView):
    required_permissions = {"DELETE": "guests.documents"}

    @extend_schema(responses={204: None})
    @transaction.atomic
    def delete(self, request, pk, doc):
        document = _document(request, pk, doc)
        audit.record(
            "guest_document.deleted",
            actor=request.user,
            hotel_id=document.hotel_id,
            obj=document.guest,
        )
        document.delete()
        return Response(status=204)


class DocumentReveal(APIView):
    required_permissions = {"POST": "guests.documents"}

    @extend_schema(request=None, responses=RevealedSerializer)
    def post(self, request, pk, doc):
        document = _document(request, pk, doc)
        audit.record(
            "guest_document.revealed",
            actor=request.user,
            hotel_id=document.hotel_id,
            obj=document.guest,
        )
        return Response({"number": document.number})
