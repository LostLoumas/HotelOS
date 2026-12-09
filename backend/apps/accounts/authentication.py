import jwt
from django.utils import timezone
from rest_framework import authentication, exceptions

from .models import UserSession
from .tokens import ACCESS_COOKIE, read_access_token

SAFE_METHODS = ("GET", "HEAD", "OPTIONS")


def enforce_csrf(request) -> None:
    check = authentication.CSRFCheck(lambda r: None)
    check.process_request(request)
    if check.process_view(request, None, (), {}):
        raise exceptions.PermissionDenied("CSRF check failed.", code="csrf_failed")


class JWTAuthentication(authentication.BaseAuthentication):
    def authenticate(self, request):
        header = request.META.get("HTTP_AUTHORIZATION", "")
        from_cookie = not header.startswith("Bearer ")
        token = request.COOKIES.get(ACCESS_COOKIE) if from_cookie else header[7:]
        if not token:
            return None
        try:
            claims = read_access_token(token)
        except jwt.InvalidTokenError:
            raise exceptions.AuthenticationFailed(
                "Session expired.", code="token_invalid"
            ) from None
        # Checked on every request so that revocation takes effect immediately.
        session = (
            UserSession.objects.select_related("user")
            .filter(
                id=claims["sid"],
                user_id=claims["sub"],
                revoked_at__isnull=True,
                expires_at__gt=timezone.now(),
                user__is_active=True,
            )
            .first()
        )
        if not session:
            raise exceptions.AuthenticationFailed("Session ended.", code="session_revoked")
        if from_cookie and request.method not in SAFE_METHODS:
            enforce_csrf(request)
        return session.user, session

    def authenticate_header(self, request):
        return "Bearer"
