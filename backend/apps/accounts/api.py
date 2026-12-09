from django.shortcuts import get_object_or_404
from django.utils import timezone
from django.utils.decorators import method_decorator
from django.views.decorators.csrf import ensure_csrf_cookie
from drf_spectacular.utils import extend_schema
from rest_framework import generics
from rest_framework.response import Response
from rest_framework.throttling import ScopedRateThrottle
from rest_framework.views import APIView

from apps.core.permissions import SIGNED_IN
from apps.core.views import PublicAPIView

from . import services, tokens
from .authentication import enforce_csrf
from .models import Membership, Role, User, UserSession
from .serializers import (
    EmailSerializer,
    InviteSerializer,
    LoginSerializer,
    MeSerializer,
    MeUpdateSerializer,
    OtpSerializer,
    ResetPasswordSerializer,
    RoleSerializer,
    RoleWriteSerializer,
    SessionSerializer,
    StaffSerializer,
    StaffUpdateSerializer,
    TwoFactorSetupSerializer,
)


def _valid(serializer_class, request, **kwargs) -> dict:
    serializer = serializer_class(data=request.data, context={"request": request}, **kwargs)
    serializer.is_valid(raise_exception=True)
    return serializer.validated_data


def _fresh(user_id) -> User:
    return User.objects.get(pk=user_id)


class AuthEndpoint(PublicAPIView):
    """Unauthenticated, but still CSRF-protected (prevents login CSRF) and rate limited."""

    throttle_classes = [ScopedRateThrottle]
    throttle_scope = "auth"

    def initial(self, request, *args, **kwargs):
        super().initial(request, *args, **kwargs)
        if request.method not in ("GET", "HEAD", "OPTIONS"):
            enforce_csrf(request)


@method_decorator(ensure_csrf_cookie, name="get")
class CsrfView(PublicAPIView):
    @extend_schema(responses={204: None})
    def get(self, request):
        return Response(status=204)


class LoginView(AuthEndpoint):
    @extend_schema(request=LoginSerializer, responses=MeSerializer)
    def post(self, request):
        data = _valid(LoginSerializer, request)
        session, refresh = services.login(
            user_agent=request.META.get("HTTP_USER_AGENT", ""), **data
        )
        response = Response(MeSerializer(_fresh(session.user_id)).data)
        tokens.set_auth_cookies(response, session, refresh)
        return response


class RefreshView(AuthEndpoint):
    throttle_scope = "public"

    @extend_schema(request=None, responses={204: None})
    def post(self, request):
        session, refresh = services.refresh(request.COOKIES.get(tokens.REFRESH_COOKIE, ""))
        response = Response(status=204)
        tokens.set_auth_cookies(response, session, refresh)
        return response


class ForgotPasswordView(AuthEndpoint):
    @extend_schema(request=EmailSerializer, responses={202: None})
    def post(self, request):
        services.request_password_reset(_valid(EmailSerializer, request)["email"])
        return Response(status=202)  # same answer whether or not the account exists


class ResetPasswordView(AuthEndpoint):
    @extend_schema(request=ResetPasswordSerializer, responses={204: None})
    def post(self, request):
        services.reset_password(**_valid(ResetPasswordSerializer, request))
        return Response(status=204)


class LogoutView(APIView):
    required_permissions = {"POST": SIGNED_IN}

    @extend_schema(request=None, responses={204: None})
    def post(self, request):
        UserSession.objects.filter(pk=request.auth.pk).update(revoked_at=timezone.now())
        response = Response(status=204)
        tokens.clear_auth_cookies(response)
        return response


class MeView(APIView):
    required_permissions = {"GET": SIGNED_IN, "PATCH": SIGNED_IN}

    @extend_schema(responses=MeSerializer)
    def get(self, request):
        return Response(MeSerializer(request.user).data)

    @extend_schema(request=MeUpdateSerializer, responses=MeSerializer)
    def patch(self, request):
        data = _valid(MeUpdateSerializer, request, partial=True)
        for field, value in data.items():
            setattr(request.user, field, value)
        request.user.save(update_fields=[*data, "updated_at"])
        return Response(MeSerializer(request.user).data)


class TwoFactorSetupView(APIView):
    required_permissions = {"POST": SIGNED_IN}

    @extend_schema(request=None, responses=TwoFactorSetupSerializer)
    def post(self, request):
        return Response(services.start_2fa(request.user))


class TwoFactorVerifyView(APIView):
    required_permissions = {"POST": SIGNED_IN}
    throttle_classes = [ScopedRateThrottle]
    throttle_scope = "auth"

    @extend_schema(request=OtpSerializer, responses={204: None})
    def post(self, request):
        services.confirm_2fa(request.user, _valid(OtpSerializer, request)["code"], request.auth.pk)
        return Response(status=204)


class SessionList(generics.ListAPIView):
    serializer_class = SessionSerializer
    required_permissions = {"GET": SIGNED_IN}

    def get_queryset(self):
        if getattr(self, "swagger_fake_view", False):
            return UserSession.objects.none()
        return self.request.user.sessions.filter(
            revoked_at__isnull=True, expires_at__gt=timezone.now()
        )


class SessionDetail(APIView):
    required_permissions = {"DELETE": SIGNED_IN}

    @extend_schema(responses={204: None})
    def delete(self, request, pk):
        session = get_object_or_404(request.user.sessions, pk=pk)
        UserSession.objects.filter(pk=session.pk).update(revoked_at=timezone.now())
        return Response(status=204)


def _staff(request):
    return Membership.objects.filter(hotel_id=request.user.hotel_id).select_related("user", "role")


class StaffList(generics.ListAPIView):
    serializer_class = StaffSerializer
    required_permissions = {"GET": "accounts.manage", "POST": "accounts.manage"}

    def get_queryset(self):
        if getattr(self, "swagger_fake_view", False):
            return Membership.objects.none()
        return _staff(self.request)

    @extend_schema(request=InviteSerializer, responses={201: StaffSerializer})
    def post(self, request):
        data = _valid(InviteSerializer, request)
        membership = services.invite_user(
            request.user,
            data["email"],
            data["full_name"],
            data["role"],
            data["preferred_locale"],
        )
        return Response(StaffSerializer(membership).data, status=201)


class StaffDetail(APIView):
    required_permissions = {"GET": "accounts.manage", "PATCH": "accounts.manage"}

    @extend_schema(responses=StaffSerializer)
    def get(self, request, pk):
        return Response(StaffSerializer(get_object_or_404(_staff(request), pk=pk)).data)

    @extend_schema(request=StaffUpdateSerializer, responses=StaffSerializer)
    def patch(self, request, pk):
        membership = get_object_or_404(_staff(request), pk=pk)
        data = _valid(StaffUpdateSerializer, request, partial=True)
        return Response(
            StaffSerializer(services.update_user(request.user, membership.pk, data)).data
        )


class StaffReset2FA(APIView):
    required_permissions = {"POST": "accounts.manage"}

    @extend_schema(request=None, responses={204: None})
    def post(self, request, pk):
        services.reset_user_2fa(request.user, get_object_or_404(_staff(request), pk=pk))
        return Response(status=204)


def _roles(request):
    return Role.objects.filter(hotel_id=request.user.hotel_id).prefetch_related("permissions")


class RoleList(generics.ListAPIView):
    serializer_class = RoleSerializer
    # Listing is needed to invite staff, so account managers may read roles.
    required_permissions = {"GET": "accounts.manage", "POST": "roles.manage"}
    pagination_class = None

    def get_queryset(self):
        if getattr(self, "swagger_fake_view", False):
            return Role.objects.none()
        return _roles(self.request).order_by("id")

    @extend_schema(request=RoleWriteSerializer, responses={201: RoleSerializer})
    def post(self, request):
        role = services.create_role(request.user, **_valid(RoleWriteSerializer, request))
        return Response(RoleSerializer(role).data, status=201)


class RoleDetail(APIView):
    required_permissions = {"PATCH": "roles.manage"}

    @extend_schema(request=RoleWriteSerializer, responses=RoleSerializer)
    def patch(self, request, pk):
        role = get_object_or_404(_roles(request), pk=pk)
        data = _valid(RoleWriteSerializer, request, partial=True)
        data.pop("code", None)  # codes are stable identifiers
        role = services.update_role(request.user, role, data)
        return Response(RoleSerializer(_roles(request).get(pk=role.pk)).data)
