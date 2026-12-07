from rest_framework import generics, serializers

from .models import AuditLog


class AuditLogSerializer(serializers.ModelSerializer):
    actor_email = serializers.EmailField(source="actor.email", read_only=True, default=None)

    class Meta:
        model = AuditLog
        fields = [
            "id",
            "at",
            "action",
            "actor_email",
            "object_type",
            "object_id",
            "changes",
            "ip",
        ]


class AuditLogList(generics.ListAPIView):
    serializer_class = AuditLogSerializer
    required_permissions = {"GET": "audit.view"}

    def get_queryset(self):
        if getattr(self, "swagger_fake_view", False):
            return AuditLog.objects.none()
        queryset = AuditLog.objects.select_related("actor").filter(
            hotel_id=self.request.user.hotel_id
        )
        for field in ("action", "object_type", "object_id"):
            if value := self.request.query_params.get(field):
                queryset = queryset.filter(**{field: value})
        return queryset
