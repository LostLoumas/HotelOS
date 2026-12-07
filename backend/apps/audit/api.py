from datetime import datetime, time, timedelta
from zoneinfo import ZoneInfo

from django.db.models import Q
from drf_spectacular.utils import extend_schema
from rest_framework import generics, serializers

from .models import AuditLog

# Areas group actions by the part before the dot. Anything not listed counts as "setup",
# so a new kind of action is never left out of the log.
AREAS = {
    "access": ("auth", "user", "role", "accounts"),
    "money": (
        "payment",
        "refund",
        "charge",
        "reconciliation",
        "payment_settings",
        "payment_provider",
        "fiscal",
        "fiscal_provider",
        "exchange_rate",
    ),
    "bookings": ("reservation", "stay"),
    "guests": ("guest", "guest_document", "guest_register", "privacy", "report"),
    "operations": ("housekeeping", "maintenance", "maintenancerequest"),
}
# Seeing the log does not widen what a role may read: without this permission the details
# of an entry are withheld, while who did what and when stays visible.
DETAIL_PERMISSIONS = {
    "money": "payments.view",
    "bookings": "guests.view",
    "guests": "guests.view",
}


def area_of(action: str) -> str:
    prefix = action.partition(".")[0]
    return next((area for area, prefixes in AREAS.items() if prefix in prefixes), "setup")


def _actions_in(prefixes) -> Q:
    query = Q()
    for prefix in prefixes:
        query |= Q(action__startswith=f"{prefix}.")
    return query


class AuditQuerySerializer(serializers.Serializer):
    area = serializers.ChoiceField(choices=[*AREAS, "setup"], required=False)
    action = serializers.CharField(required=False)
    actor = serializers.UUIDField(required=False)
    object_type = serializers.CharField(required=False)
    object_id = serializers.CharField(required=False)
    # Whole days on the hotel's calendar, both included.
    date_from = serializers.DateField(required=False)
    date_to = serializers.DateField(required=False)


class AuditLogSerializer(serializers.ModelSerializer):
    actor_name = serializers.CharField(source="actor.full_name", read_only=True, default=None)
    actor_email = serializers.EmailField(source="actor.email", read_only=True, default=None)
    changes = serializers.SerializerMethodField()
    changes_hidden = serializers.SerializerMethodField()

    class Meta:
        model = AuditLog
        fields = [
            "id",
            "at",
            "action",
            "actor",
            "actor_name",
            "actor_email",
            "object_type",
            "object_id",
            "changes",
            "changes_hidden",
            "ip",
        ]

    def _may_read(self, entry) -> bool:
        needed = DETAIL_PERMISSIONS.get(area_of(entry.action))
        return not needed or needed in self.context["request"].user.permission_codes

    def get_changes(self, entry) -> dict:
        return entry.changes if self._may_read(entry) else {}

    def get_changes_hidden(self, entry) -> bool:
        return bool(entry.changes) and not self._may_read(entry)


@extend_schema(parameters=[AuditQuerySerializer])
class AuditLogList(generics.ListAPIView):
    serializer_class = AuditLogSerializer
    required_permissions = {"GET": "audit.view"}

    def get_queryset(self):
        if getattr(self, "swagger_fake_view", False):
            return AuditLog.objects.none()
        params = AuditQuerySerializer(data=self.request.query_params)
        params.is_valid(raise_exception=True)
        wanted = params.validated_data
        queryset = AuditLog.objects.select_related("actor").filter(
            hotel_id=self.request.user.hotel_id
        )
        for field in ("action", "actor", "object_type", "object_id"):
            if field in wanted:
                queryset = queryset.filter(**{field: wanted[field]})
        if area := wanted.get("area"):
            if area == "setup":
                listed = [prefix for prefixes in AREAS.values() for prefix in prefixes]
                queryset = queryset.exclude(_actions_in(listed))
            else:
                queryset = queryset.filter(_actions_in(AREAS[area]))
        # Before setup the hotel has no timezone yet.
        zone = ZoneInfo(self.request.user.membership.hotel.timezone or "UTC")
        if start := wanted.get("date_from"):
            queryset = queryset.filter(at__gte=datetime.combine(start, time.min, zone))
        if end := wanted.get("date_to"):
            queryset = queryset.filter(
                at__lt=datetime.combine(end + timedelta(days=1), time.min, zone)
            )
        return queryset
