import uuid
from datetime import timedelta

from django.db.models import Q
from django.shortcuts import get_object_or_404
from drf_spectacular.utils import OpenApiParameter, extend_schema
from rest_framework import generics, serializers
from rest_framework.response import Response
from rest_framework.views import APIView

from apps.availability import services as availability
from apps.availability.models import RoomAllocation
from apps.core import idempotency
from apps.core.errors import DomainError
from apps.pricing import engine
from apps.pricing.models import RatePlan
from apps.rooms.models import Room, RoomCategory

from . import services
from .models import Reservation, ReservationNote
from .serializers import (
    AssignSerializer,
    AvailabilitySerializer,
    CalendarSerializer,
    CancelSerializer,
    NoteSerializer,
    QuoteRequestSerializer,
    QuoteSerializer,
    ReservationCreateSerializer,
    ReservationSerializer,
    ReservationSummarySerializer,
    RoomChangeSerializer,
    SearchSerializer,
    VersionSerializer,
)

MAX_CALENDAR_DAYS = 62


def _valid(serializer_class, request, data=None) -> dict:
    serializer = serializer_class(
        data=request.data if data is None else data, context={"request": request}
    )
    serializer.is_valid(raise_exception=True)
    return serializer.validated_data


def _full(request, pk) -> Response:
    reservation = get_object_or_404(
        Reservation.objects.select_related("guest", "hotel").prefetch_related(
            "rooms__category",
            "rooms__allocations__room",
            "rooms__snapshots",
            "notes__author",
            "history",
            "folios",
        ),
        pk=pk,
        hotel_id=request.user.hotel_id,
    )
    return Response(ReservationSerializer(reservation).data)


class AvailabilityView(APIView):
    required_permissions = {"GET": "reservations.view"}

    @extend_schema(parameters=[SearchSerializer], responses=AvailabilitySerializer(many=True))
    def get(self, request):
        query = _valid(SearchSerializer, request, request.query_params)
        hotel = request.user.hotel
        check_in, check_out = query["check_in"], query["check_out"]
        if not 1 <= (check_out - check_in).days <= engine.MAX_NIGHTS:
            raise DomainError("invalid_dates", "Check the arrival and departure dates.")
        today = availability.business_date(hotel)
        plans = list(
            RatePlan.objects.filter(hotel=hotel, is_active=True).select_related(
                "cancellation_policy", "deposit_policy"
            )
        )
        results = []
        for category in RoomCategory.objects.filter(hotel=hotel):
            offers = []
            for plan in plans:
                if not plan.rules.filter(category=category).exists():
                    continue
                stay = engine.StayRequest(
                    category=category,
                    rate_plan=plan,
                    check_in=check_in,
                    check_out=check_out,
                    adults=query["adults"],
                    children_ages=tuple(query["children_ages"]),
                )
                total, code = None, None
                try:
                    total = engine.price(hotel, stay, today)["total"]
                except DomainError as error:
                    code = error.code
                offers.append(
                    {
                        "rate_plan": plan.id,
                        "name": plan.name,
                        "currency": plan.currency,
                        "total": total,
                        "unavailable_code": code,
                    }
                )
            results.append(
                {
                    "category": category.id,
                    "code": category.code,
                    "name": category.name,
                    "available": availability.free_count(category, hotel, check_in, check_out),
                    "offers": offers,
                }
            )
        return Response(AvailabilitySerializer(results, many=True).data)


class QuoteView(APIView):
    required_permissions = {"POST": "reservations.create"}

    @extend_schema(request=QuoteRequestSerializer, responses={201: QuoteSerializer})
    def post(self, request):
        data = _valid(QuoteRequestSerializer, request)
        quote = services.create_quote(request.user.hotel, data["rooms"], data.get("promo_code", ""))
        return Response(QuoteSerializer(quote).data, status=201)


class ReservationList(generics.ListAPIView):
    serializer_class = ReservationSummarySerializer
    required_permissions = {"GET": "reservations.view", "POST": "reservations.create"}

    def get_queryset(self):
        if getattr(self, "swagger_fake_view", False):
            return Reservation.objects.none()
        queryset = (
            Reservation.objects.filter(hotel_id=self.request.user.hotel_id)
            .select_related("guest")
            .prefetch_related("rooms__snapshots")
        )
        params = self.request.query_params
        if term := params.get("q", "").strip():
            queryset = queryset.filter(
                Q(reference__icontains=term)
                | Q(guest__full_name__icontains=term)
                | Q(guest__email__icontains=term)
            )
        if guest := params.get("guest"):
            try:
                guest = uuid.UUID(guest)
            except ValueError:
                return queryset.none()
            queryset = queryset.filter(Q(guest_id=guest) | Q(rooms__occupants__guest_id=guest))
            queryset = queryset.distinct()
        for field in ("status", "source"):
            if value := params.get(field):
                queryset = queryset.filter(**{field: value})
        return queryset

    @extend_schema(
        parameters=[OpenApiParameter(n, str) for n in ("q", "status", "source", "guest")],
    )
    def get(self, request, *args, **kwargs):
        return super().get(request, *args, **kwargs)

    @extend_schema(
        request=ReservationCreateSerializer,
        responses={201: ReservationSerializer},
        parameters=[OpenApiParameter("Idempotency-Key", str, "header", required=True)],
    )
    def post(self, request):
        data = _valid(ReservationCreateSerializer, request)
        hotel_id = request.user.hotel_id
        result = idempotency.run_once(
            f"reservation:{hotel_id}",
            request.headers.get("Idempotency-Key", ""),
            request.data,
            lambda: {"id": str(services.create(hotel_id, data, request.user).id)},
        )
        response = _full(request, result["id"])
        response.status_code = 201
        return response


class ReservationDetail(APIView):
    required_permissions = {"GET": "reservations.view"}

    @extend_schema(responses=ReservationSerializer)
    def get(self, request, pk):
        return _full(request, pk)


class ConfirmView(APIView):
    required_permissions = {"POST": "reservations.modify"}

    @extend_schema(request=VersionSerializer, responses=ReservationSerializer)
    def post(self, request, pk):
        data = _valid(VersionSerializer, request)
        services.confirm(request.user.hotel_id, pk, request.user, data.get("version"))
        return _full(request, pk)


class CancelView(APIView):
    required_permissions = {"POST": "reservations.cancel"}

    @extend_schema(request=CancelSerializer, responses=ReservationSerializer)
    def post(self, request, pk):
        data = _valid(CancelSerializer, request)
        services.cancel(request.user.hotel_id, pk, request.user, **data)
        return _full(request, pk)


class NoteList(APIView):
    required_permissions = {"POST": "reservations.modify"}

    @extend_schema(request=NoteSerializer, responses={201: NoteSerializer})
    def post(self, request, pk):
        data = _valid(NoteSerializer, request)
        reservation = get_object_or_404(Reservation, pk=pk, hotel_id=request.user.hotel_id)
        note = ReservationNote.objects.create(
            reservation=reservation, author=request.user, body=data["body"]
        )
        return Response(NoteSerializer(note).data, status=201)


class RoomLineView(APIView):
    required_permissions = {"PATCH": "reservations.modify"}

    @extend_schema(request=RoomChangeSerializer, responses=ReservationSerializer)
    def patch(self, request, pk):
        data = dict(_valid(RoomChangeSerializer, request))
        version = data.pop("version", None)
        if not data:
            raise serializers.ValidationError("nothing_to_change")
        reservation = services.modify_room(request.user.hotel_id, pk, data, request.user, version)
        return _full(request, reservation.pk)


class AssignView(APIView):
    required_permissions = {"POST": "frontdesk.operate"}

    @extend_schema(request=AssignSerializer, responses=ReservationSerializer)
    def post(self, request, pk):
        room = _valid(AssignSerializer, request)["room"]
        line = services.assign_room(request.user.hotel_id, pk, room, request.user)
        return _full(request, line.reservation_id)


class CalendarView(APIView):
    required_permissions = {"GET": "reservations.view"}

    @extend_schema(
        parameters=[OpenApiParameter("start", str), OpenApiParameter("days", int)],
        responses=CalendarSerializer,
    )
    def get(self, request):
        hotel = request.user.hotel
        today = availability.business_date(hotel)
        try:
            start = serializers.DateField().to_internal_value(
                request.query_params.get("start") or today.isoformat()
            )
            days = int(request.query_params.get("days", 14))
        except (ValueError, serializers.ValidationError):
            raise DomainError("invalid_dates", "Check the dates.") from None
        end = start + timedelta(days=min(max(days, 1), MAX_CALENDAR_DAYS))
        allocations = availability.live(
            RoomAllocation.objects.filter(
                hotel=hotel, stay__overlap=availability.stay_range(start, end)
            )
        ).select_related("reservation_room__reservation__guest", "maintenance_request")
        entries = []
        for a in allocations:
            reservation = a.reservation_room.reservation if a.reservation_room else None
            label = ""
            if reservation:
                label = f"{reservation.guest.full_name} · {reservation.reference}"
            elif a.maintenance_request:
                label = a.maintenance_request.title
            entries.append(
                {
                    "room": a.room_id,
                    "kind": a.kind,
                    "start": a.stay.lower,
                    "end": a.stay.upper,
                    "reservation_id": reservation.id if reservation else None,
                    "label": label,
                    "status": reservation.status if reservation else "",
                    "pinned": a.pinned,
                    "request_id": a.maintenance_request_id,
                }
            )
        rooms = [
            {
                "id": r.id,
                "number": r.number,
                "category": r.category.code,
                "service_state": r.service_state,
            }
            for r in Room.objects.filter(hotel=hotel).select_related("category")
        ]
        return Response(
            CalendarSerializer(
                {"start": start, "end": end, "today": today, "rooms": rooms, "entries": entries}
            ).data
        )
