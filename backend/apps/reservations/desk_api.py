"""The front desk and the guest register."""

import csv
import io
import uuid

from django.db.models import Q
from django.http import HttpResponse
from django.shortcuts import get_object_or_404
from drf_spectacular.types import OpenApiTypes
from drf_spectacular.utils import OpenApiParameter, extend_schema
from rest_framework import serializers
from rest_framework.response import Response
from rest_framework.views import APIView

from apps.audit import services as audit
from apps.availability import services as availability
from apps.availability.models import RoomAllocation
from apps.core.errors import DomainError
from apps.guests.api import GuestDetailSerializer
from apps.payments import services as folios

from . import register, stay
from .api import _full, _valid
from .models import ReservationRoom, Status
from .serializers import ReservationSerializer


class CheckInSerializer(serializers.Serializer):
    accept_unready = serializers.BooleanField(required=False)


class CheckOutSerializer(serializers.Serializer):
    allow_balance = serializers.BooleanField(required=False)


class NoShowSerializer(serializers.Serializer):
    waive_penalty = serializers.BooleanField(required=False)


class ExtendSerializer(serializers.Serializer):
    check_out = serializers.DateField()


class _LineAction(APIView):
    required_permissions = {"POST": "frontdesk.operate"}
    body: type[serializers.Serializer]

    def post(self, request, pk):
        data = _valid(self.body, request)
        reservation = self.perform(request.user.hotel_id, pk, actor=request.user, **data)
        return _full(request, reservation.pk)


class CheckInView(_LineAction):
    body = CheckInSerializer
    perform = staticmethod(stay.check_in)

    @extend_schema(request=CheckInSerializer, responses=ReservationSerializer)
    def post(self, request, pk):
        return super().post(request, pk)


class CheckOutView(_LineAction):
    body = CheckOutSerializer
    perform = staticmethod(stay.check_out)

    @extend_schema(request=CheckOutSerializer, responses=ReservationSerializer)
    def post(self, request, pk):
        return super().post(request, pk)


class NoShowView(_LineAction):
    body = NoShowSerializer
    perform = staticmethod(stay.no_show)

    @extend_schema(request=NoShowSerializer, responses=ReservationSerializer)
    def post(self, request, pk):
        return super().post(request, pk)


class ExtendView(_LineAction):
    required_permissions = {"POST": "reservations.modify"}
    body = ExtendSerializer
    perform = staticmethod(stay.extend)

    @extend_schema(request=ExtendSerializer, responses=ReservationSerializer)
    def post(self, request, pk):
        return super().post(request, pk)


class OccupantSerializer(serializers.Serializer):
    guest = GuestDetailSerializer()
    is_primary = serializers.BooleanField()
    has_document = serializers.SerializerMethodField()
    missing = serializers.SerializerMethodField()

    def get_has_document(self, occupant) -> bool:
        return bool(occupant.guest.documents.all())

    def get_missing(self, occupant) -> list[str]:
        return register.missing(occupant.guest)


class RegisterGuestSerializer(GuestDetailSerializer):
    guest_id = serializers.UUIDField(required=False)

    class Meta(GuestDetailSerializer.Meta):
        fields = [
            "guest_id",
            "full_name",
            "surname",
            "given_name",
            "nationality",
            "residence_country",
            "residence_place",
            "birth_date",
            "birth_place",
        ]
        extra_kwargs = {"full_name": {"required": False}}

    def validate(self, data):
        if not data.get("guest_id") and not data.get("full_name"):
            raise serializers.ValidationError({"full_name": "required"})
        return data


def _occupants(request, pk) -> Response:
    line = get_object_or_404(ReservationRoom, pk=pk, hotel_id=request.user.hotel_id)
    occupants = line.occupants.select_related("guest").prefetch_related("guest__documents")
    return Response(OccupantSerializer(occupants, many=True).data)


class OccupantList(APIView):
    required_permissions = {"GET": "guests.view", "POST": "frontdesk.operate"}

    @extend_schema(responses=OccupantSerializer(many=True))
    def get(self, request, pk):
        return _occupants(request, pk)

    @extend_schema(request=RegisterGuestSerializer, responses=OccupantSerializer(many=True))
    def post(self, request, pk):
        data = _valid(RegisterGuestSerializer, request)
        stay.register_guest(request.user.hotel_id, pk, data, request.user)
        return _occupants(request, pk)


class OccupantDetail(APIView):
    required_permissions = {"DELETE": "frontdesk.operate"}

    @extend_schema(responses={204: None})
    def delete(self, request, pk, guest):
        stay.remove_guest(request.user.hotel_id, pk, guest, request.user)
        return Response(status=204)


class DeskStaySerializer(serializers.Serializer):
    line = serializers.UUIDField()
    reservation = serializers.UUIDField()
    reference = serializers.CharField()
    guest_name = serializers.CharField()
    category_name = serializers.JSONField()
    room_number = serializers.CharField(allow_null=True)
    housekeeping_status = serializers.CharField(allow_null=True)
    check_in = serializers.DateField()
    check_out = serializers.DateField()
    adults = serializers.IntegerField()
    children = serializers.IntegerField()
    balance = serializers.DecimalField(max_digits=14, decimal_places=2)
    currency = serializers.CharField()


class TodaySerializer(serializers.Serializer):
    date = serializers.DateField()
    arrivals = DeskStaySerializer(many=True)
    departures = DeskStaySerializer(many=True)
    in_house = DeskStaySerializer(many=True)


class TodayView(APIView):
    required_permissions = {"GET": "frontdesk.operate"}

    @extend_schema(responses=TodaySerializer)
    def get(self, request):
        hotel = request.user.hotel
        today = availability.business_date(hotel)
        lines = list(
            ReservationRoom.objects.filter(hotel=hotel)
            .filter(Q(status=Status.CONFIRMED, check_in__lte=today) | Q(status=Status.CHECKED_IN))
            .select_related("reservation__guest", "category")
            .order_by("check_in", "id")
        )
        rooms = {
            a.reservation_room_id: a.room
            for a in RoomAllocation.objects.filter(
                reservation_room__in=lines, released_at__isnull=True
            ).select_related("room")
        }
        balances: dict[uuid.UUID, str] = {}

        def row(line):
            reservation = line.reservation
            if reservation.id not in balances:
                folio = folios.folio_for(hotel.id, reservation, reservation.currency)
                balances[reservation.id] = folios.balance(folio)
            room = rooms.get(line.id)
            return {
                "line": line.id,
                "reservation": reservation.id,
                "reference": reservation.reference,
                "guest_name": reservation.guest.full_name,
                "category_name": line.category.name,
                "room_number": room.number if room else None,
                "housekeeping_status": room.housekeeping_status if room else None,
                "check_in": line.check_in,
                "check_out": line.check_out,
                "adults": line.adults,
                "children": len(line.children_ages),
                "balance": balances[reservation.id],
                "currency": reservation.currency,
            }

        in_house = [line for line in lines if line.status == Status.CHECKED_IN]
        return Response(
            TodaySerializer(
                {
                    "date": today,
                    "arrivals": [row(x) for x in lines if x.status == Status.CONFIRMED],
                    "departures": [row(x) for x in in_house if x.check_out <= today],
                    "in_house": [row(x) for x in in_house],
                }
            ).data
        )


class GuestRegisterView(APIView):
    """Foreign guests who arrived or left in a period, as a spreadsheet."""

    required_permissions = {"GET": "guests.documents"}

    @extend_schema(
        parameters=[OpenApiParameter("start", str), OpenApiParameter("end", str)],
        responses={(200, "text/csv"): OpenApiTypes.STR},
    )
    def get(self, request):
        hotel = request.user.hotel
        today = availability.business_date(hotel)
        field = serializers.DateField()
        try:
            start = field.to_internal_value(request.query_params.get("start") or str(today))
            end = field.to_internal_value(request.query_params.get("end") or str(today))
        except serializers.ValidationError:
            raise DomainError("invalid_dates", "Check the dates.") from None
        if not 0 <= (end - start).days <= 92:
            raise DomainError("invalid_dates", "Choose up to three months.")
        rows = register.rows(hotel, start, end)
        audit.record(
            "guest_register.exported",
            actor=request.user,
            hotel_id=hotel.id,
            changes={"start": start, "end": end, "rows": len(rows)},
        )
        out = io.StringIO()
        writer = csv.DictWriter(out, register.COLUMNS)
        writer.writeheader()
        writer.writerows(rows)
        response = HttpResponse("﻿" + out.getvalue(), content_type="text/csv; charset=utf-8")
        name = f"guest-register-{start}-{end}.csv"
        response["Content-Disposition"] = f'attachment; filename="{name}"'
        return response
