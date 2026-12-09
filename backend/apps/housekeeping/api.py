import uuid

from django.db import transaction
from django.db.models import Q
from django.shortcuts import get_object_or_404
from drf_spectacular.utils import OpenApiParameter, extend_schema
from rest_framework import serializers
from rest_framework.response import Response
from rest_framework.views import APIView

from apps.accounts import staff
from apps.audit import services as audit
from apps.availability import services as availability
from apps.core.errors import DomainError
from apps.rooms.models import Room

from . import services
from .models import Task, TaskEvent


class EventSerializer(serializers.ModelSerializer):
    actor_name = serializers.CharField(source="actor.full_name", default="")

    class Meta:
        model = TaskEvent
        fields = ["from_status", "to_status", "note", "actor_name", "created_at"]


class TaskSerializer(serializers.ModelSerializer):
    room_number = serializers.CharField(source="room.number")
    assignee_name = serializers.CharField(source="assignee.full_name", default="")
    events = EventSerializer(many=True)

    class Meta:
        model = Task
        fields = [
            "id",
            "room",
            "room_number",
            "date",
            "type",
            "status",
            "priority",
            "assignee",
            "assignee_name",
            "notes",
            "events",
        ]


class TaskCreateSerializer(serializers.Serializer):
    room = serializers.UUIDField()
    date = serializers.DateField()
    type = serializers.ChoiceField(choices=Task.Type.choices)
    priority = serializers.ChoiceField(choices=Task.Priority.choices, required=False)
    assignee = serializers.UUIDField(required=False, allow_null=True)
    notes = serializers.CharField(max_length=2000, required=False, allow_blank=True)


class TaskChangeSerializer(serializers.Serializer):
    priority = serializers.ChoiceField(choices=Task.Priority.choices, required=False)
    assignee = serializers.UUIDField(required=False, allow_null=True)
    notes = serializers.CharField(max_length=2000, required=False, allow_blank=True)


class ProgressSerializer(serializers.Serializer):
    status = serializers.ChoiceField(choices=["pending", "in_progress", "done"])
    note = serializers.CharField(max_length=500, required=False, allow_blank=True)


class InspectionSerializer(serializers.Serializer):
    passed = serializers.BooleanField()
    note = serializers.CharField(max_length=500, required=False, allow_blank=True)


class ScheduleSerializer(serializers.Serializer):
    date = serializers.DateField(required=False)


class ScheduledSerializer(serializers.Serializer):
    created = serializers.IntegerField()


class BoardRoomSerializer(serializers.Serializer):
    id = serializers.UUIDField()
    number = serializers.CharField()
    floor = serializers.CharField(allow_blank=True)
    category = serializers.CharField()
    status = serializers.CharField()
    housekeeping_status = serializers.CharField()
    departing = serializers.BooleanField()


def _valid(serializer_class, request) -> dict:
    serializer = serializer_class(data=request.data)
    serializer.is_valid(raise_exception=True)
    return dict(serializer.validated_data)


def _assignee(hotel_id, data: dict) -> None:
    """Replace a user id with the person, who must be able to do the work."""
    if "assignee" not in data or data["assignee"] is None:
        return
    wanted: uuid.UUID = data["assignee"]
    people = {u.id: u for u in staff.with_permission(hotel_id, "housekeeping.work")}
    if wanted not in people:
        raise DomainError("not_found", "Staff member not found.", status=404)
    data["assignee"] = people[wanted]


def _task(pk) -> Response:
    task = Task.objects.select_related("room", "assignee").prefetch_related("events__actor")
    return Response(TaskSerializer(task.get(pk=pk)).data)


class TaskList(APIView):
    required_permissions = {"GET": "housekeeping.view", "POST": "housekeeping.manage"}

    @extend_schema(parameters=[OpenApiParameter("date", str)], responses=TaskSerializer(many=True))
    def get(self, request):
        hotel = request.user.hotel
        today = availability.business_date(hotel)
        try:
            day = serializers.DateField().to_internal_value(
                request.query_params.get("date") or str(today)
            )
        except serializers.ValidationError:
            raise DomainError("invalid_dates", "Check the dates.") from None
        wanted = Q(date=day)
        if day == today:
            wanted |= Q(date__lt=today, status__in=services.OPEN)  # unfinished work carries over
        tasks = (
            Task.objects.filter(wanted, hotel=hotel)
            .select_related("room", "assignee")
            .prefetch_related("events__actor")
        )
        codes = request.user.permission_codes
        if "housekeeping.work" in codes and "housekeeping.manage" not in codes:
            tasks = tasks.filter(Q(assignee=request.user) | Q(assignee__isnull=True))
        return Response(TaskSerializer(tasks, many=True).data)

    @extend_schema(request=TaskCreateSerializer, responses={201: TaskSerializer})
    @transaction.atomic
    def post(self, request):
        data = _valid(TaskCreateSerializer, request)
        hotel_id = request.user.hotel_id
        room = get_object_or_404(Room, pk=data.pop("room"), hotel_id=hotel_id)
        _assignee(hotel_id, data)
        task = services.create(room, data, request.user)
        response = _task(task.pk)
        response.status_code = 201
        return response


class TaskDetail(APIView):
    required_permissions = {"PATCH": "housekeeping.manage"}

    @extend_schema(request=TaskChangeSerializer, responses=TaskSerializer)
    @transaction.atomic
    def patch(self, request, pk):
        data = _valid(TaskChangeSerializer, request)
        task = get_object_or_404(Task, pk=pk, hotel_id=request.user.hotel_id)
        _assignee(task.hotel_id, data)
        for field, value in data.items():
            setattr(task, field, value)
        task.save()
        audit.record(
            "housekeeping.task_changed",
            actor=request.user,
            hotel_id=task.hotel_id,
            obj=task,
            changes={k: str(v) for k, v in data.items()},
        )
        return _task(task.pk)


class TaskStatus(APIView):
    required_permissions = {"POST": "housekeeping.work"}

    @extend_schema(request=ProgressSerializer, responses=TaskSerializer)
    def post(self, request, pk):
        data = _valid(ProgressSerializer, request)
        services.progress(
            request.user.hotel_id, pk, data["status"], data.get("note", ""), request.user
        )
        return _task(pk)


class TaskInspection(APIView):
    required_permissions = {"POST": "housekeeping.inspect"}

    @extend_schema(request=InspectionSerializer, responses=TaskSerializer)
    def post(self, request, pk):
        data = _valid(InspectionSerializer, request)
        services.inspect(
            request.user.hotel_id, pk, data["passed"], data.get("note", ""), request.user
        )
        return _task(pk)


class Schedule(APIView):
    required_permissions = {"POST": "housekeeping.manage"}

    @extend_schema(request=ScheduleSerializer, responses=ScheduledSerializer)
    def post(self, request):
        hotel = request.user.hotel
        day = _valid(ScheduleSerializer, request).get("date") or availability.business_date(hotel)
        return Response({"created": services.schedule(hotel, day, request.user)})


class Board(APIView):
    required_permissions = {"GET": "housekeeping.view"}

    @extend_schema(responses=BoardRoomSerializer(many=True))
    def get(self, request):
        return Response(BoardRoomSerializer(services.board(request.user.hotel), many=True).data)


class Staff(APIView):
    required_permissions = {"GET": "housekeeping.manage"}

    @extend_schema(responses=staff.AssigneeSerializer(many=True))
    def get(self, request):
        people = staff.with_permission(request.user.hotel_id, "housekeeping.work")
        return Response(staff.AssigneeSerializer(people, many=True).data)
