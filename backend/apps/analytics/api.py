from django.http import HttpResponse
from drf_spectacular.types import OpenApiTypes
from drf_spectacular.utils import extend_schema
from rest_framework import serializers
from rest_framework.response import Response
from rest_framework.views import APIView

from apps.audit import services as audit
from apps.core.errors import DomainError
from apps.core.money import CURRENCY_CHOICES
from apps.reservations.models import Status

from . import exports, services


class FilterSerializer(serializers.Serializer):
    start = serializers.DateField()
    end = serializers.DateField(help_text="Included")
    currency = serializers.ChoiceField(CURRENCY_CHOICES, required=False)
    category = serializers.UUIDField(required=False)
    status = serializers.ChoiceField(Status.choices, required=False)

    def validate(self, data):
        if not 0 <= (data["end"] - data["start"]).days <= 366:
            raise DomainError("invalid_dates", "Choose up to one year.")
        return data


class ExportSerializer(FilterSerializer):
    report = serializers.ChoiceField(sorted(exports.REPORTS))


class RevenueSerializer(serializers.Serializer):
    room = serializers.CharField()
    service = serializers.CharField()
    penalty = serializers.CharField()
    adjustment = serializers.CharField()
    total = serializers.CharField()


class OwedSerializer(serializers.Serializer):
    departed = serializers.CharField()
    in_house = serializers.CharField()
    upcoming = serializers.CharField()
    credit = serializers.CharField()
    total = serializers.CharField()


class MethodTotalSerializer(serializers.Serializer):
    method = serializers.CharField()
    amount = serializers.CharField()


class CategoryRevenueSerializer(serializers.Serializer):
    category = serializers.UUIDField(allow_null=True)
    name = serializers.DictField(child=serializers.CharField())
    room_revenue = serializers.CharField()


class FinancialSerializer(serializers.Serializer):
    currency = serializers.CharField()
    revenue = RevenueSerializer()
    tax = serializers.CharField()
    tourist_tax = serializers.CharField()
    charged = serializers.CharField()
    received = serializers.CharField()
    received_by_method = MethodTotalSerializer(many=True)
    refunded = serializers.CharField()
    net_received = serializers.CharField()
    owed = OwedSerializer()
    by_category = CategoryRevenueSerializer(many=True)
    today = serializers.CharField()
    month = serializers.CharField()
    year = serializers.CharField()


class SourceSerializer(serializers.Serializer):
    source = serializers.CharField()
    bookings = serializers.IntegerField()


class RoomRevenueSerializer(serializers.Serializer):
    currency = serializers.CharField()
    room_revenue = serializers.CharField()
    nights = serializers.IntegerField()
    adr = serializers.CharField(allow_null=True)
    revpar = serializers.CharField(allow_null=True)


class PerformanceSerializer(serializers.Serializer):
    available_nights = serializers.IntegerField()
    sold_nights = serializers.IntegerField()
    occupancy = serializers.CharField(allow_null=True)
    average_stay = serializers.CharField(allow_null=True)
    bookings = serializers.IntegerField()
    cancelled = serializers.IntegerField()
    no_show = serializers.IntegerField()
    cancellation_rate = serializers.CharField(allow_null=True)
    sources = SourceSerializer(many=True)
    currencies = RoomRevenueSerializer(many=True)


class TodayFiguresSerializer(serializers.Serializer):
    date = serializers.DateField()
    rooms = serializers.IntegerField()
    occupied = serializers.IntegerField()
    available = serializers.IntegerField()
    out_of_order = serializers.IntegerField()
    arrivals_expected = serializers.IntegerField()
    arrivals_done = serializers.IntegerField()
    departures_expected = serializers.IntegerField()
    departures_done = serializers.IntegerField()
    pending_reservations = serializers.IntegerField()
    occupancy = serializers.CharField(allow_null=True)


class TaskCountSerializer(serializers.Serializer):
    type = serializers.CharField()
    status = serializers.CharField()
    count = serializers.IntegerField()


class PriorityCountSerializer(serializers.Serializer):
    priority = serializers.CharField()
    count = serializers.IntegerField()


class ActivitySerializer(serializers.Serializer):
    arrivals = serializers.IntegerField()
    departures = serializers.IntegerField()
    no_shows = serializers.IntegerField()
    tasks = TaskCountSerializer(many=True)
    maintenance_opened = serializers.IntegerField()
    maintenance_resolved = serializers.IntegerField()
    maintenance_open = PriorityCountSerializer(many=True)


def _query(request, serializer_class=FilterSerializer) -> dict:
    serializer = serializer_class(data=request.query_params)
    serializer.is_valid(raise_exception=True)
    return serializer.validated_data


class Operations(APIView):
    required_permissions = {"GET": "analytics.operations"}

    @extend_schema(responses=TodayFiguresSerializer)
    def get(self, request):
        return Response(TodayFiguresSerializer(services.today(request.user.hotel)).data)


class Financial(APIView):
    required_permissions = {"GET": "analytics.financial"}

    @extend_schema(parameters=[FilterSerializer], responses=FinancialSerializer(many=True))
    def get(self, request):
        data = services.financial(request.user.hotel, services.Filters(**_query(request)))
        return Response(FinancialSerializer(data, many=True).data)


class Performance(APIView):
    required_permissions = {"GET": "analytics.operations"}

    @extend_schema(parameters=[FilterSerializer], responses=PerformanceSerializer)
    def get(self, request):
        data = services.performance(
            request.user.hotel,
            services.Filters(**_query(request)),
            with_money="analytics.financial" in request.user.permission_codes,
        )
        return Response(PerformanceSerializer(data).data)


class Activity(APIView):
    required_permissions = {"GET": "analytics.operations"}

    @extend_schema(parameters=[FilterSerializer], responses=ActivitySerializer)
    def get(self, request):
        data = services.activity(request.user.hotel, services.Filters(**_query(request)))
        return Response(ActivitySerializer(data).data)


class Export(APIView):
    required_permissions = {"GET": "reports.export"}

    @extend_schema(parameters=[ExportSerializer], responses={(200, "text/csv"): OpenApiTypes.STR})
    def get(self, request):
        query = dict(_query(request, ExportSerializer))
        report = query.pop("report")
        hotel = request.user.hotel
        body = exports.build(hotel, report, services.Filters(**query))
        audit.record(
            "report.exported",
            actor=request.user,
            hotel_id=hotel.id,
            changes={"report": report, **query},
        )
        response = HttpResponse(body, content_type="text/csv; charset=utf-8")
        response["Content-Disposition"] = (
            f'attachment; filename="{report}-{query["start"]}-{query["end"]}.csv"'
        )
        return response
