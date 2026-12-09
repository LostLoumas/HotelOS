import json

from django.http import HttpResponse
from django.shortcuts import get_object_or_404
from drf_spectacular.types import OpenApiTypes
from drf_spectacular.utils import extend_schema
from rest_framework import serializers
from rest_framework.response import Response
from rest_framework.views import APIView

from apps.core.errors import DomainError
from apps.guests.models import Guest

from . import services
from .models import DataRequest


class DataRequestSerializer(serializers.ModelSerializer):
    guest_name = serializers.CharField(source="guest.full_name")

    class Meta:
        model = DataRequest
        fields = [
            "id",
            "guest",
            "guest_name",
            "type",
            "status",
            "due_on",
            "outcome_note",
            "created_at",
        ]


class DataRequestCreateSerializer(serializers.Serializer):
    guest = serializers.UUIDField()
    type = serializers.ChoiceField(choices=DataRequest.Type.choices)


class ResolutionSerializer(serializers.Serializer):
    status = serializers.ChoiceField(choices=["done", "refused"])
    outcome_note = serializers.CharField(max_length=1000, required=False, allow_blank=True)


def _valid(serializer_class, request) -> dict:
    serializer = serializer_class(data=request.data)
    serializer.is_valid(raise_exception=True)
    return serializer.validated_data


class RequestList(APIView):
    required_permissions = {"GET": "privacy.manage", "POST": "privacy.manage"}

    @extend_schema(responses=DataRequestSerializer(many=True))
    def get(self, request):
        requests = DataRequest.objects.filter(hotel_id=request.user.hotel_id)
        return Response(
            DataRequestSerializer(requests.select_related("guest")[:200], many=True).data
        )

    @extend_schema(request=DataRequestCreateSerializer, responses={201: DataRequestSerializer})
    def post(self, request):
        data = _valid(DataRequestCreateSerializer, request)
        guest = get_object_or_404(
            Guest.objects.select_related("hotel"), pk=data["guest"], hotel_id=request.user.hotel_id
        )
        created = services.open_request(guest, data["type"], request.user)
        return Response(DataRequestSerializer(created).data, status=201)


class Export(APIView):
    required_permissions = {"POST": "privacy.manage"}

    @extend_schema(request=None, responses={(200, "application/json"): OpenApiTypes.OBJECT})
    def post(self, request, pk):
        found = get_object_or_404(
            DataRequest.objects.select_related("guest"), pk=pk, hotel_id=request.user.hotel_id
        )
        if found.type != DataRequest.Type.ACCESS:
            raise DomainError("invalid_status", "This is not an access request.", status=409)
        data = services.export(found.guest, request.user)
        response = HttpResponse(
            json.dumps(data, indent=2, ensure_ascii=False), content_type="application/json"
        )
        response["Content-Disposition"] = f'attachment; filename="guest-data-{found.id}.json"'
        return response


class Anonymise(APIView):
    required_permissions = {"POST": "privacy.manage"}

    @extend_schema(request=None, responses=DataRequestSerializer)
    def post(self, request, pk):
        done = services.anonymise(request.user.hotel_id, pk, request.user)
        return Response(DataRequestSerializer(done).data)


class Resolve(APIView):
    required_permissions = {"POST": "privacy.manage"}

    @extend_schema(request=ResolutionSerializer, responses=DataRequestSerializer)
    def post(self, request, pk):
        data = _valid(ResolutionSerializer, request)
        done = services.resolve(
            request.user.hotel_id,
            pk,
            data["status"],
            data.get("outcome_note", ""),
            request.user,
        )
        return Response(DataRequestSerializer(done).data)
