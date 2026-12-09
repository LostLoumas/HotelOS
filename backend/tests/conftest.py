import itertools

import pytest
from django.core.cache import cache
from django.utils import timezone
from rest_framework.test import APIClient

from apps.accounts import services, tokens
from apps.accounts.models import Membership, User, UserSession
from apps.hotels import services as hotels

PASSWORD = "correct-horse-battery-staple"
_counter = itertools.count()


@pytest.fixture(autouse=True)
def _clear_cache():
    cache.clear()
    yield
    cache.clear()


def build_hotel():
    hotel = hotels.create_hotel()
    services.seed_roles(hotel)
    return hotel


def build_user(hotel, role="owner", *, two_factor=True, email=None):
    user = User.objects.create_user(
        email or f"{role}{next(_counter)}@example.test", PASSWORD, full_name=f"Test {role}"
    )
    if two_factor:
        user.totp_secret = "JBSWY3DPEHPK3PXPJBSWY3DPEHPK3PXP"
        user.totp_confirmed_at = timezone.now()
        user.save()
    Membership.objects.create(user=user, hotel=hotel, role=hotel.roles.get(code=role))
    return User.objects.get(pk=user.pk)


def client_for(user) -> APIClient:
    session = UserSession.objects.create(
        user=user,
        refresh_hash="x",
        expires_at=timezone.now() + timezone.timedelta(days=1),
    )
    client = APIClient()
    client.credentials(HTTP_AUTHORIZATION=f"Bearer {tokens.access_token(session)}")
    client.session_record = session
    return client


@pytest.fixture
def hotel(db):
    return build_hotel()


@pytest.fixture
def owner(hotel):
    return build_user(hotel, "owner")


@pytest.fixture
def owner_api(owner):
    return client_for(owner)


@pytest.fixture
def browser(db):
    """A client that behaves like the web app: cookies, with CSRF enforced."""
    client = APIClient(enforce_csrf_checks=True)
    client.get("/api/v1/auth/csrf")
    client.credentials(HTTP_X_CSRFTOKEN=client.cookies["csrftoken"].value)
    return client
