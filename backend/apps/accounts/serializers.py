from drf_spectacular.types import OpenApiTypes
from drf_spectacular.utils import extend_schema_field
from rest_framework import serializers

from apps.localization.countries import LOCALE_CHOICES

from . import catalog
from .models import Membership, Role, UserSession


class LoginSerializer(serializers.Serializer):
    email = serializers.EmailField()
    password = serializers.CharField(max_length=200, trim_whitespace=False)
    otp = serializers.CharField(max_length=10, required=False, allow_blank=True, default="")


class EmailSerializer(serializers.Serializer):
    email = serializers.EmailField()


class ResetPasswordSerializer(serializers.Serializer):
    uid = serializers.CharField(max_length=100)
    token = serializers.CharField(max_length=100)
    password = serializers.CharField(max_length=200, trim_whitespace=False)


class OtpSerializer(serializers.Serializer):
    code = serializers.CharField(max_length=10)


class TwoFactorSetupSerializer(serializers.Serializer):
    secret = serializers.CharField()
    otpauth_uri = serializers.CharField()


class RoleSummarySerializer(serializers.ModelSerializer):
    name = serializers.DictField(child=serializers.CharField())

    class Meta:
        model = Role
        fields = ["id", "code", "name"]


class MeHotelSerializer(serializers.Serializer):
    id = serializers.UUIDField()
    name = serializers.CharField()
    status = serializers.CharField()
    country_code = serializers.CharField(allow_blank=True)
    default_currency = serializers.CharField(allow_blank=True)
    timezone = serializers.CharField(allow_blank=True)
    configured = serializers.BooleanField(source="is_configured")


class MeSerializer(serializers.Serializer):
    id = serializers.UUIDField()
    email = serializers.EmailField()
    full_name = serializers.CharField()
    preferred_locale = serializers.ChoiceField(choices=LOCALE_CHOICES)
    two_factor_enabled = serializers.BooleanField()
    must_set_up_2fa = serializers.BooleanField()
    permissions = serializers.SerializerMethodField()
    role = RoleSummarySerializer(source="membership.role", allow_null=True)
    hotel = MeHotelSerializer(allow_null=True)

    def get_permissions(self, user) -> list[str]:
        return sorted(user.permission_codes)


class MeUpdateSerializer(serializers.Serializer):
    full_name = serializers.CharField(max_length=200, required=False)
    preferred_locale = serializers.ChoiceField(choices=LOCALE_CHOICES, required=False)


class SessionSerializer(serializers.ModelSerializer):
    current = serializers.SerializerMethodField()

    class Meta:
        model = UserSession
        fields = ["id", "created_at", "user_agent", "ip", "expires_at", "current"]

    def get_current(self, session) -> bool:
        auth = self.context["request"].auth
        return bool(auth) and auth.pk == session.pk


class StaffSerializer(serializers.ModelSerializer):
    """A staff member, identified by membership id."""

    email = serializers.EmailField(source="user.email")
    full_name = serializers.CharField(source="user.full_name")
    preferred_locale = serializers.CharField(source="user.preferred_locale")
    two_factor_enabled = serializers.BooleanField(source="user.two_factor_enabled")
    role = RoleSummarySerializer()
    last_login = serializers.DateTimeField(source="user.last_login", allow_null=True)

    class Meta:
        model = Membership
        fields = [
            "id",
            "email",
            "full_name",
            "preferred_locale",
            "is_active",
            "two_factor_enabled",
            "role",
            "last_login",
        ]


@extend_schema_field(OpenApiTypes.UUID)
class HotelRoleField(serializers.PrimaryKeyRelatedField):
    def get_queryset(self):
        return Role.objects.filter(hotel_id=self.context["request"].user.hotel_id)


class InviteSerializer(serializers.Serializer):
    email = serializers.EmailField()
    full_name = serializers.CharField(max_length=200)
    role = HotelRoleField()
    preferred_locale = serializers.ChoiceField(choices=LOCALE_CHOICES, default="pt-PT")


class StaffUpdateSerializer(serializers.Serializer):
    full_name = serializers.CharField(max_length=200, required=False)
    role = HotelRoleField(required=False)
    preferred_locale = serializers.ChoiceField(choices=LOCALE_CHOICES, required=False)
    is_active = serializers.BooleanField(required=False)


class RoleSerializer(serializers.ModelSerializer):
    name = serializers.DictField(child=serializers.CharField(max_length=100))
    permissions = serializers.SerializerMethodField()

    class Meta:
        model = Role
        fields = ["id", "code", "name", "is_system", "permissions"]

    def get_permissions(self, role) -> list[str]:
        return sorted(p.code for p in role.permissions.all())


class RoleWriteSerializer(serializers.Serializer):
    code = serializers.SlugField(max_length=40)
    name = serializers.DictField(child=serializers.CharField(max_length=100), allow_empty=False)
    permissions = serializers.ListField(
        child=serializers.ChoiceField(choices=sorted(catalog.MATRIX))
    )
