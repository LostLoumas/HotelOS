import datetime
import hashlib
import secrets

import jwt
from django.conf import settings
from django.utils import timezone

ALGORITHM = "HS256"
ACCESS_COOKIE = "hotelos_access"
REFRESH_COOKIE = "hotelos_refresh"
REFRESH_PATH = "/api/v1/auth/"


def access_token(session) -> str:
    now = timezone.now()
    claims = {
        "sub": str(session.user_id),
        "sid": str(session.id),
        "typ": "access",
        "iat": now,
        "exp": now + datetime.timedelta(seconds=settings.ACCESS_TOKEN_SECONDS),
    }
    return jwt.encode(claims, settings.JWT_SIGNING_KEY, algorithm=ALGORITHM)


def read_access_token(token: str) -> dict:
    claims = jwt.decode(
        token,
        settings.JWT_SIGNING_KEY,
        algorithms=[ALGORITHM],
        options={"require": ["exp", "sub", "sid", "typ"]},
    )
    if claims["typ"] != "access":
        raise jwt.InvalidTokenError("wrong token type")
    return claims


def new_secret() -> str:
    return secrets.token_urlsafe(32)


def digest(secret: str) -> str:
    return hashlib.sha256(secret.encode()).hexdigest()


def set_auth_cookies(response, session, refresh: str) -> None:
    common = {"httponly": True, "secure": settings.AUTH_COOKIE_SECURE, "samesite": "Lax"}
    response.set_cookie(
        ACCESS_COOKIE, access_token(session), max_age=settings.ACCESS_TOKEN_SECONDS, **common
    )
    response.set_cookie(
        REFRESH_COOKIE,
        refresh,
        max_age=settings.REFRESH_TOKEN_SECONDS,
        path=REFRESH_PATH,
        **common,
    )


def clear_auth_cookies(response) -> None:
    response.delete_cookie(ACCESS_COOKIE, samesite="Lax")
    response.delete_cookie(REFRESH_COOKIE, path=REFRESH_PATH, samesite="Lax")
