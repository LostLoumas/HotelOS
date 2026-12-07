"""Who can be given a piece of work."""

from rest_framework import serializers

from .models import Membership


class AssigneeSerializer(serializers.Serializer):
    id = serializers.UUIDField()
    full_name = serializers.CharField()


def with_permission(hotel_id, code: str):
    return [
        m.user
        for m in Membership.objects.filter(
            hotel_id=hotel_id,
            is_active=True,
            user__is_active=True,
            role__permissions__code=code,
        )
        .select_related("user")
        .order_by("user__full_name")
    ]
