from rest_framework import serializers

from apps.guests.api import GuestSerializer
from apps.localization.countries import LOCALE_CHOICES
from apps.payments import services as ledger

from . import billing, services
from .models import Reservation, ReservationNote, ReservationRoom, Status, StatusHistory


class ServiceSelectionSerializer(serializers.Serializer):
    service = serializers.UUIDField()
    quantity = serializers.IntegerField(min_value=1, max_value=100)


class RoomRequestSerializer(serializers.Serializer):
    category = serializers.UUIDField()
    rate_plan = serializers.UUIDField()
    check_in = serializers.DateField()
    check_out = serializers.DateField()
    adults = serializers.IntegerField(min_value=1, max_value=20)
    children_ages = serializers.ListField(
        child=serializers.IntegerField(min_value=0, max_value=17), required=False, max_length=10
    )
    services = ServiceSelectionSerializer(many=True, required=False)
    tourist_exempt = serializers.IntegerField(min_value=0, max_value=20, required=False)


class QuoteRequestSerializer(serializers.Serializer):
    rooms = RoomRequestSerializer(many=True, allow_empty=False, max_length=20)
    promo_code = serializers.CharField(max_length=30, required=False, allow_blank=True)


class QuoteSerializer(serializers.Serializer):
    id = serializers.UUIDField()
    currency = serializers.CharField()
    total = serializers.DecimalField(max_digits=14, decimal_places=2)
    expires_at = serializers.DateTimeField()
    result = serializers.JSONField()


class NewGuestSerializer(GuestSerializer):
    class Meta(GuestSerializer.Meta):
        fields = [f for f in GuestSerializer.Meta.fields if f != "id"]


class ReservationCreateSerializer(QuoteRequestSerializer):
    guest_id = serializers.UUIDField(required=False)
    guest = NewGuestSerializer(required=False)
    source = serializers.ChoiceField(choices=Reservation.Source.choices)
    status = serializers.ChoiceField(
        choices=[Status.CONFIRMED, Status.AWAITING_PAYMENT, Status.PENDING], required=False
    )
    payment_due_at = serializers.DateTimeField(required=False)
    locale = serializers.ChoiceField(choices=LOCALE_CHOICES, required=False)
    group_name = serializers.CharField(max_length=200, required=False, allow_blank=True)
    special_requests = serializers.CharField(max_length=2000, required=False, allow_blank=True)
    expected_total = serializers.DecimalField(max_digits=14, decimal_places=2, required=False)


class RoomLineSerializer(serializers.ModelSerializer):
    category_name = serializers.JSONField(source="category.name")
    room_number = serializers.SerializerMethodField()
    room_id = serializers.SerializerMethodField()
    pinned = serializers.SerializerMethodField()
    price = serializers.SerializerMethodField()
    housekeeping_status = serializers.SerializerMethodField()

    class Meta:
        model = ReservationRoom
        fields = [
            "id",
            "category",
            "category_name",
            "rate_plan",
            "check_in",
            "check_out",
            "adults",
            "children_ages",
            "status",
            "room_id",
            "room_number",
            "pinned",
            "price",
            "arrived_at",
            "departed_at",
            "housekeeping_status",
        ]

    def _allocation(self, line):
        return next((a for a in line.allocations.all() if a.released_at is None), None)

    def get_room_number(self, line) -> str | None:
        allocation = self._allocation(line)
        return allocation.room.number if allocation else None

    def get_room_id(self, line) -> str | None:
        allocation = self._allocation(line)
        return str(allocation.room_id) if allocation else None

    def get_pinned(self, line) -> bool:
        allocation = self._allocation(line)
        return bool(allocation and allocation.pinned)

    def get_housekeeping_status(self, line) -> str | None:
        allocation = self._allocation(line)
        return allocation.room.housekeeping_status if allocation else None

    def get_price(self, line) -> dict:
        return list(line.snapshots.all())[-1].data


class NoteSerializer(serializers.ModelSerializer):
    author_name = serializers.CharField(source="author.full_name", read_only=True)

    class Meta:
        model = ReservationNote
        fields = ["id", "body", "author_name", "created_at"]


class HistorySerializer(serializers.ModelSerializer):
    class Meta:
        model = StatusHistory
        fields = ["from_status", "to_status", "reason", "created_at"]


class ReservationSummarySerializer(serializers.ModelSerializer):
    guest_name = serializers.CharField(source="guest.full_name")
    check_in = serializers.SerializerMethodField()
    check_out = serializers.SerializerMethodField()
    rooms_count = serializers.SerializerMethodField()
    total = serializers.SerializerMethodField()

    class Meta:
        model = Reservation
        fields = [
            "id",
            "reference",
            "guest_name",
            "status",
            "source",
            "currency",
            "check_in",
            "check_out",
            "rooms_count",
            "total",
        ]

    def get_check_in(self, r) -> str:
        return min(line.check_in for line in r.rooms.all()).isoformat()

    def get_check_out(self, r) -> str:
        return max(line.check_out for line in r.rooms.all()).isoformat()

    def get_rooms_count(self, r) -> int:
        return len(r.rooms.all())

    def get_total(self, r) -> str:
        return f"{sum(list(line.snapshots.all())[-1].total for line in r.rooms.all()):.2f}"


class ReservationSerializer(ReservationSummarySerializer):
    guest = GuestSerializer()
    rooms = RoomLineSerializer(many=True)
    notes = NoteSerializer(many=True)
    history = HistorySerializer(many=True)
    folio_id = serializers.SerializerMethodField()
    cancellation_penalty = serializers.SerializerMethodField()
    outstanding = serializers.SerializerMethodField()

    class Meta(ReservationSummarySerializer.Meta):
        fields = [
            *ReservationSummarySerializer.Meta.fields,
            "version",
            "locale",
            "group_name",
            "promo_code",
            "special_requests",
            "payment_due_at",
            "payment_method",
            "guest",
            "rooms",
            "notes",
            "history",
            "folio_id",
            "cancellation_penalty",
            "outstanding",
        ]

    def get_folio_id(self, r) -> str | None:
        folio = r.folios.first()
        return str(folio.id) if folio else None

    def get_outstanding(self, r) -> str:
        """Still to be collected, counting money already on its way."""
        folio = r.folios.first()
        if not folio:
            return "0.00"
        return f"{billing.expected(r, folio) - ledger.committed(folio):.2f}"

    def get_cancellation_penalty(self, r) -> str:
        return f"{services.penalty_for(r):.2f}"


class CancelSerializer(serializers.Serializer):
    reason = serializers.CharField(max_length=300, required=False, allow_blank=True)
    waive_penalty = serializers.BooleanField(required=False)
    version = serializers.IntegerField(required=False)


class VersionSerializer(serializers.Serializer):
    version = serializers.IntegerField(required=False)


class RoomChangeSerializer(serializers.Serializer):
    version = serializers.IntegerField(required=False)
    category = serializers.UUIDField(required=False)
    rate_plan = serializers.UUIDField(required=False)
    check_in = serializers.DateField(required=False)
    check_out = serializers.DateField(required=False)
    adults = serializers.IntegerField(min_value=1, max_value=20, required=False)
    children_ages = serializers.ListField(
        child=serializers.IntegerField(min_value=0, max_value=17), required=False
    )


class AssignSerializer(serializers.Serializer):
    room = serializers.UUIDField()


class SearchSerializer(serializers.Serializer):
    check_in = serializers.DateField()
    check_out = serializers.DateField()
    adults = serializers.IntegerField(min_value=1, max_value=20, default=2)
    children_ages = serializers.CharField(required=False, allow_blank=True, default="")

    def validate_children_ages(self, value):
        try:
            ages = [int(v) for v in value.split(",") if v.strip()]
        except ValueError:
            raise serializers.ValidationError("invalid") from None
        if any(not 0 <= age <= 17 for age in ages) or len(ages) > 10:
            raise serializers.ValidationError("invalid")
        return ages


class OfferSerializer(serializers.Serializer):
    rate_plan = serializers.UUIDField()
    name = serializers.JSONField()
    currency = serializers.CharField()
    total = serializers.CharField(allow_null=True)
    unavailable_code = serializers.CharField(allow_null=True)


class AvailabilitySerializer(serializers.Serializer):
    category = serializers.UUIDField()
    code = serializers.CharField()
    name = serializers.JSONField()
    available = serializers.IntegerField()
    offers = OfferSerializer(many=True)


class CalendarEntrySerializer(serializers.Serializer):
    room = serializers.UUIDField()
    kind = serializers.CharField()
    start = serializers.DateField()
    end = serializers.DateField()
    reservation_id = serializers.UUIDField(allow_null=True)
    label = serializers.CharField(allow_blank=True)
    status = serializers.CharField(allow_blank=True)
    pinned = serializers.BooleanField()
    request_id = serializers.UUIDField(allow_null=True)


class CalendarRoomSerializer(serializers.Serializer):
    id = serializers.UUIDField()
    number = serializers.CharField()
    category = serializers.CharField()
    service_state = serializers.CharField()


class CalendarSerializer(serializers.Serializer):
    start = serializers.DateField()
    end = serializers.DateField()
    today = serializers.DateField()
    rooms = CalendarRoomSerializer(many=True)
    entries = CalendarEntrySerializer(many=True)
