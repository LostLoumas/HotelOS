from django.core import mail

from apps.accounts.models import Membership
from apps.audit.models import AuditLog

from .conftest import build_hotel, build_user, client_for


def role_id(hotel, code):
    return str(hotel.roles.get(code=code).id)


def invite(api, hotel, role, email="new@example.test"):
    return api.post(
        "/api/v1/users",
        {"email": email, "full_name": "New Person", "role": role_id(hotel, role)},
        format="json",
    )


def url(user):
    return f"/api/v1/users/{user.membership.id}"


def test_invite_emails_a_set_password_link(hotel, owner_api, django_capture_on_commit_callbacks):
    with django_capture_on_commit_callbacks(execute=True):
        response = invite(owner_api, hotel, "receptionist", "New@Example.test")
    assert response.status_code == 201
    assert response.data["email"] == "new@example.test"
    assert "/pt-PT/reset-password#uid=" in mail.outbox[0].body
    assert not Membership.objects.get(id=response.data["id"]).user.has_usable_password()
    assert invite(owner_api, hotel, "receptionist").data["code"] == "email_taken"


def test_manager_cannot_create_a_more_powerful_account(hotel):
    api = client_for(build_user(hotel, "manager"))
    for role in ("owner", "accountant", "system_admin"):
        assert invite(api, hotel, role).data["code"] == "permission_escalation"
    assert invite(api, hotel, "receptionist").status_code == 201


def test_manager_cannot_touch_the_owner(hotel, owner):
    api = client_for(build_user(hotel, "manager"))
    response = api.patch(url(owner), {"is_active": False}, format="json")
    assert response.data["code"] == "permission_escalation"
    assert api.post(url(owner) + "/reset-2fa").status_code == 403


def test_nobody_changes_their_own_access(hotel, owner, owner_api):
    response = owner_api.patch(url(owner), {"role": role_id(hotel, "manager")}, format="json")
    assert response.data["code"] == "cannot_change_own_access"
    own_role = f"/api/v1/roles/{owner.membership.role_id}"
    assert owner_api.patch(own_role, {"permissions": []}, format="json").status_code == 403


def test_the_last_active_owner_cannot_be_removed(hotel, owner):
    admin_role_with_everything = hotel.roles.get(code="manager")
    admin_role_with_everything.permissions.set(hotel.roles.get(code="owner").permissions.all())
    api = client_for(build_user(hotel, "manager"))
    assert api.patch(url(owner), {"is_active": False}, format="json").data["code"] == "last_owner"
    build_user(hotel, "owner")
    assert api.patch(url(owner), {"is_active": False}, format="json").status_code == 200


def test_deactivation_ends_sessions_and_is_audited(hotel, owner_api):
    target = build_user(hotel, "receptionist", two_factor=False)
    session = client_for(target)
    assert owner_api.patch(url(target), {"is_active": False}, format="json").status_code == 200
    assert session.get("/api/v1/auth/me").status_code == 401
    entry = AuditLog.objects.get(action="user.updated")
    assert entry.changes["is_active"] == {"from": True, "to": False}


def test_custom_role_takes_effect_on_the_next_request(hotel, owner_api):
    created = owner_api.post(
        "/api/v1/roles",
        {"code": "night_audit", "name": {"en": "Night audit"}, "permissions": ["audit.view"]},
        format="json",
    )
    assert created.status_code == 201
    user = build_user(hotel, "night_audit", two_factor=False)
    assert client_for(user).get("/api/v1/audit-logs").status_code == 200
    owner_api.patch(f"/api/v1/roles/{created.data['id']}", {"permissions": []}, format="json")
    assert client_for(user).get("/api/v1/audit-logs").status_code == 403


def test_another_hotels_records_are_invisible(hotel, owner_api):
    other = build_hotel()
    stranger = build_user(other, "owner")
    assert owner_api.get(url(stranger)).status_code == 404
    assert invite(owner_api, other, "receptionist").status_code == 400
    assert stranger.email not in [
        u["email"] for u in owner_api.get("/api/v1/users").data["results"]
    ]
    client_for(stranger).patch("/api/v1/hotel/settings", {"hold_minutes": 5}, format="json")
    assert owner_api.get("/api/v1/audit-logs").data["results"] == []
