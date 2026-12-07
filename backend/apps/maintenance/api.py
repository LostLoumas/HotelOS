from django.shortcuts import get_object_or_404
from drf_spectacular.utils import extend_schema
from rest_framework import serializers
from rest_framework.response import Response
from rest_framework.views import APIView

from apps.accounts import staff
from apps.audit import crud
from apps.core.api import HotelModelSerializer

from . import services
from .models import MaintenanceComment, MaintenanceRequest


class CommentSerializer(serializers.ModelSerializer):
    author_name = serializers.CharField(source="author.full_name", read_only=True)

    class Meta:
        model = MaintenanceComment
        fields = ["id", "body", "author_name", "created_at"]


class MaintenanceSerializer(HotelModelSerializer):
    room_number = serializers.CharField(source="room.number", read_only=True)
    assignee_name = serializers.CharField(source="assignee.full_name", read_only=True, default="")
    comments = CommentSerializer(many=True, read_only=True)

    class Meta:
        model = MaintenanceRequest
        fields = [
            "id",
            "room",
            "room_number",
            "type",
            "title",
            "description",
            "priority",
            "status",
            "created_at",
            "assignee",
            "assignee_name",
            "comments",
        ]
        read_only_fields = ["status", "assignee"]


class MaintenanceUpdateSerializer(serializers.Serializer):
    status = serializers.ChoiceField(choices=MaintenanceRequest.Status.choices, required=False)
    assignee = serializers.UUIDField(required=False, allow_null=True)


class BlockSerializer(serializers.Serializer):
    start = serializers.DateField()
    end = serializers.DateField(help_text="First night the room is sellable again")


class MaintenanceList(crud.HotelList):
    queryset = MaintenanceRequest.objects.select_related("room", "assignee").prefetch_related(
        "comments__author"
    )
    serializer_class = MaintenanceSerializer
    required_permissions = {"GET": "maintenance.report", "POST": "maintenance.report"}

    def perform_create(self, serializer):
        obj = serializer.save(hotel_id=self.request.user.hotel_id, reported_by=self.request.user)
        self._audit("created", obj)


def _request(request, pk) -> MaintenanceRequest:
    return get_object_or_404(MaintenanceRequest, pk=pk, hotel_id=request.user.hotel_id)


class MaintenanceDetail(APIView):
    required_permissions = {"PATCH": "maintenance.work"}

    @extend_schema(request=MaintenanceUpdateSerializer, responses=MaintenanceSerializer)
    def patch(self, request, pk):
        serializer = MaintenanceUpdateSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        obj = _request(request, pk)
        data = serializer.validated_data
        if "assignee" in data:
            services.assign(obj, data["assignee"], request.user)
        if "status" in data:
            services.set_status(obj, data["status"], request.user)
        return Response(MaintenanceSerializer(obj, context={"request": request}).data)


class CommentList(APIView):
    required_permissions = {"POST": "maintenance.report"}

    @extend_schema(request=CommentSerializer, responses={201: CommentSerializer})
    def post(self, request, pk):
        serializer = CommentSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        comment = serializer.save(request=_request(request, pk), author=request.user)
        return Response(CommentSerializer(comment).data, status=201)


class StaffList(APIView):
    required_permissions = {"GET": "maintenance.work"}

    @extend_schema(responses=staff.AssigneeSerializer(many=True))
    def get(self, request):
        people = staff.with_permission(request.user.hotel_id, "maintenance.work")
        return Response(staff.AssigneeSerializer(people, many=True).data)


class BlockView(APIView):
    required_permissions = {"POST": "maintenance.block", "DELETE": "maintenance.block"}

    @extend_schema(request=BlockSerializer, responses={204: None})
    def post(self, request, pk):
        serializer = BlockSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        services.block_room(_request(request, pk), actor=request.user, **serializer.validated_data)
        return Response(status=204)

    @extend_schema(responses={204: None})
    def delete(self, request, pk):
        services.unblock_room(_request(request, pk), request.user)
        return Response(status=204)
