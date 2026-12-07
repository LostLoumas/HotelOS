import re
import uuid
from pathlib import Path

import pytest
from django.urls import get_resolver
from rest_framework.permissions import AllowAny

from apps.accounts import catalog
from apps.core.permissions import SIGNED_IN

from .conftest import build_user, client_for

DOC = Path(__file__).resolve().parents[2] / "docs" / "05-permissions.md"
PUBLIC = {
    "health/live",
    "health/ready",
    "health/jobs",
    "schema",
    "public/hotel",
    "public/i18n/locales",
    "public/site",
    "public/room-categories",
    "public/room-categories/<slug:slug>",
    "public/room-categories/<slug:slug>/calendar",
    "public/services",
    "public/availability",
    "public/quotes",
    "public/holds",
    "public/holds/<str:token>",
    "public/bookings",
    "public/bookings/<str:reference>",
    "public/bookings/<str:reference>/cancel",
    "public/booking-links",
    "public/bookings/<str:reference>/payments",
    "public/payments/<uuid:pk>/status",
    "public/fake-payments/<uuid:pk>",
    "webhooks/payments/<slug:provider>/<uuid:account>",
    "auth/csrf",
    "auth/login",
    "auth/refresh",
    "auth/password/forgot",
    "auth/password/reset",
}
METHODS = ("get", "post", "put", "patch", "delete")


def endpoints(patterns=None, prefix=""):
    for pattern in patterns if patterns is not None else get_resolver().url_patterns:
        route = prefix + str(pattern.pattern)
        if hasattr(pattern, "url_patterns"):
            yield from endpoints(pattern.url_patterns, route)
        elif route.startswith("api/v1/"):  # media files are served outside the API
            yield route.removeprefix("api/v1/"), pattern.callback.view_class


PROTECTED = [
    (route, method.upper(), view.required_permissions[method.upper()])
    for route, view in endpoints()
    if route not in PUBLIC
    for method in METHODS
    if method in view.http_method_names
    and hasattr(view, method)
    and method.upper() in getattr(view, "required_permissions", {})
]


def test_catalog_matches_the_documented_matrix():
    text = DOC.read_text()
    header = re.search(r"^\| Permission \|(.*)\|$", text, re.M).group(1)
    columns = [cell.strip() for cell in header.split("|")]
    documented = {}
    for code, cells in re.findall(r"^\| `([a-z_]+\.[a-z_]+)` \|(.*)\|$", text, re.M):
        marks = [cell.strip() for cell in cells.split("|")]
        documented[code] = {role for role, mark in zip(columns, marks, strict=True) if mark == "●"}
    assert documented == {code: set(roles.split()) for code, roles in catalog.MATRIX.items()}


def test_every_endpoint_declares_its_access():
    for route, view in endpoints():
        if route in PUBLIC:
            continue
        assert view.permission_classes != [AllowAny], f"{route} is public but not listed"
        declared = getattr(view, "required_permissions", {})
        for method in METHODS:
            if hasattr(view, method) and method in view.http_method_names:
                assert method.upper() in declared, f"{method.upper()} {route} declares nothing"
        for code in declared.values():
            assert code == SIGNED_IN or code in catalog.MATRIX, f"{route}: unknown {code}"


def test_anonymous_requests_are_refused(client, db):
    for route, method, _ in PROTECTED:
        response = client.generic(method, "/api/v1/" + _fill(route))
        assert response.status_code == 401, f"{method} {route}"


def _fill(route):
    route = route.replace("<str:code>", "PT").replace("<slug:provider>", "fake")
    return re.sub(r"<uuid:\w+>", str(uuid.uuid4()), route)


@pytest.mark.parametrize("abbreviation", catalog.ROLES)
def test_every_endpoint_enforces_the_matrix(hotel, abbreviation):
    role = catalog.ROLES[abbreviation][0]
    granted = catalog.role_permissions(abbreviation)
    user = build_user(hotel, role)
    for route, method, required in PROTECTED:
        if route == "auth/logout":
            continue  # would end the session used by the loop
        response = client_for(user).generic(
            method, "/api/v1/" + _fill(route), "{}", content_type="application/json"
        )
        allowed = required == SIGNED_IN or required in granted
        assert (response.status_code != 403) is allowed, (
            f"{role} {method} {route}: {response.status_code}"
        )
