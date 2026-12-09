import re

import pyotp
import pytest
from django.core import mail
from django.db import connection

from apps.accounts.models import User, UserSession
from apps.audit.models import AuditLog

from .conftest import PASSWORD, build_user, client_for

LOGIN = "/api/v1/auth/login"
REFRESH = "/api/v1/auth/refresh"
ME = "/api/v1/auth/me"


def sign_in(browser, user, **extra):
    return browser.post(LOGIN, {"email": user.email, "password": PASSWORD, **extra}, format="json")


@pytest.fixture
def receptionist(hotel):
    return build_user(hotel, "receptionist", two_factor=False)


def test_login_sets_http_only_cookies_and_authenticates(browser, receptionist):
    response = sign_in(browser, receptionist)
    assert response.status_code == 200
    assert response.data["role"]["code"] == "receptionist"
    assert "password" not in response.content.decode()
    for name in ("hotelos_access", "hotelos_refresh"):
        assert response.cookies[name]["httponly"]
        assert response.cookies[name]["samesite"] == "Lax"
    assert browser.get(ME).status_code == 200


def test_login_without_csrf_token_is_refused(browser, receptionist):
    browser.credentials()
    assert sign_in(browser, receptionist).status_code == 403


def test_cookie_authenticated_writes_need_csrf(browser, receptionist):
    sign_in(browser, receptionist)
    token = browser.cookies["csrftoken"].value
    browser.credentials()
    assert browser.patch(ME, {"full_name": "X"}, format="json").status_code == 403
    browser.credentials(HTTP_X_CSRFTOKEN=token)
    assert browser.patch(ME, {"full_name": "X"}, format="json").status_code == 200


def test_unknown_email_and_wrong_password_look_the_same(browser, receptionist):
    wrong = browser.post(LOGIN, {"email": receptionist.email, "password": "no"}, format="json")
    unknown = browser.post(LOGIN, {"email": "no@example.test", "password": "no"}, format="json")
    assert wrong.status_code == unknown.status_code == 401
    assert wrong.data == unknown.data


def test_account_locks_after_repeated_failures(browser, receptionist):
    for _ in range(5):
        browser.post(LOGIN, {"email": receptionist.email, "password": "no"}, format="json")
    response = sign_in(browser, receptionist)
    assert response.status_code == 429 and response.data["code"] == "account_locked"
    assert AuditLog.objects.filter(action="auth.login_failed").count() == 5


def test_two_factor_login_rejects_a_replayed_code(browser, hotel):
    user = build_user(hotel, "owner")
    assert sign_in(browser, user).data["code"] == "otp_required"
    code = pyotp.TOTP(user.totp_secret).now()
    assert sign_in(browser, user, otp=code).status_code == 200
    browser.cookies.pop("hotelos_access")
    assert sign_in(browser, user, otp=code).data["code"] == "otp_invalid"


def test_privileged_user_must_enrol_before_doing_anything(browser, hotel):
    user = build_user(hotel, "manager", two_factor=False)
    assert sign_in(browser, user).data["must_set_up_2fa"] is True
    token = browser.cookies["csrftoken"].value
    browser.credentials(HTTP_X_CSRFTOKEN=token)
    blocked = browser.get("/api/v1/users")
    assert blocked.status_code == 403 and blocked.data["code"] == "two_factor_setup_required"

    other = client_for(user)
    secret = browser.post("/api/v1/auth/2fa/setup").data["secret"]
    verify = browser.post(
        "/api/v1/auth/2fa/verify", {"code": pyotp.TOTP(secret).now()}, format="json"
    )
    assert verify.status_code == 204
    assert browser.get("/api/v1/users").status_code == 200
    assert other.get(ME).status_code == 401  # sessions without a second factor end
    with connection.cursor() as cursor:
        cursor.execute("SELECT totp_secret FROM accounts_user WHERE id = %s", [user.id])
        assert secret not in cursor.fetchone()[0]


def test_refresh_rotates_and_reuse_ends_the_session(browser, receptionist, settings):
    settings.REFRESH_REUSE_GRACE_SECONDS = 0
    sign_in(browser, receptionist)
    first = browser.cookies["hotelos_refresh"].value
    assert browser.post(REFRESH).status_code == 204
    second = browser.cookies["hotelos_refresh"].value
    assert first != second

    browser.cookies["hotelos_refresh"] = first  # a stolen, already used token
    assert browser.post(REFRESH).status_code == 401
    assert UserSession.objects.get().revoked_at is not None
    assert browser.get(ME).status_code == 401
    assert AuditLog.objects.filter(action="auth.refresh_reuse").exists()


def test_simultaneous_refresh_is_not_treated_as_theft(browser, receptionist):
    sign_in(browser, receptionist)
    first = browser.cookies["hotelos_refresh"].value
    browser.post(REFRESH)
    browser.cookies["hotelos_refresh"] = first
    assert browser.post(REFRESH).status_code == 409
    assert UserSession.objects.get().revoked_at is None


@pytest.mark.parametrize("token", ["", "garbage", "garbage.secret"])
def test_malformed_refresh_tokens_are_refused(browser, token):
    browser.cookies["hotelos_refresh"] = token
    assert browser.post(REFRESH).status_code == 401


def test_a_guessed_session_id_cannot_end_a_session(browser, receptionist):
    sign_in(browser, receptionist)
    session = UserSession.objects.get()
    browser.cookies["hotelos_refresh"] = f"{session.id}.guess"
    assert browser.post(REFRESH).status_code == 401
    session.refresh_from_db()
    assert session.revoked_at is None


def test_logout_revokes_the_session(receptionist):
    api = client_for(receptionist)
    assert api.post("/api/v1/auth/logout").status_code == 204
    assert api.get(ME).status_code == 401


def test_a_user_can_end_only_their_own_sessions(hotel, receptionist):
    mine, other = client_for(receptionist), client_for(build_user(hotel, "housekeeping"))
    url = f"/api/v1/auth/sessions/{other.session_record.id}"
    assert mine.delete(url).status_code == 404
    assert len(mine.get("/api/v1/auth/sessions").data["results"]) == 1


def test_password_reset_by_email(browser, receptionist, django_capture_on_commit_callbacks):
    existing = client_for(receptionist)
    with django_capture_on_commit_callbacks(execute=True):
        response = browser.post(
            "/api/v1/auth/password/forgot", {"email": receptionist.email}, format="json"
        )
    assert response.status_code == 202
    uid, token = re.search(r"#uid=([^&]+)&token=(\S+)", mail.outbox[0].body).groups()
    data = {"uid": uid, "token": token, "password": "short"}
    weak = browser.post("/api/v1/auth/password/reset", data, format="json")
    assert "password_too_short" in weak.data["errors"]["password"]
    data["password"] = "a-new-long-passphrase-42"
    assert browser.post("/api/v1/auth/password/reset", data, format="json").status_code == 204
    assert User.objects.get(pk=receptionist.pk).check_password(data["password"])
    assert existing.get(ME).status_code == 401
    reused = browser.post("/api/v1/auth/password/reset", data, format="json")
    assert reused.data["code"] == "reset_link_invalid"


def test_forgot_password_does_not_reveal_accounts(browser, django_capture_on_commit_callbacks):
    with django_capture_on_commit_callbacks(execute=True):
        response = browser.post(
            "/api/v1/auth/password/forgot", {"email": "no@example.test"}, format="json"
        )
    assert response.status_code == 202 and not mail.outbox


def test_auth_endpoints_are_rate_limited(browser):
    codes = [
        browser.post(
            "/api/v1/auth/password/forgot", {"email": "a@example.test"}, format="json"
        ).status_code
        for _ in range(21)
    ]
    assert codes[-1] == 429


def test_a_forged_forwarded_address_is_ignored(browser, receptionist):
    browser.post(
        LOGIN,
        {"email": receptionist.email, "password": "no"},
        format="json",
        HTTP_X_FORWARDED_FOR="203.0.113.9",
    )
    assert AuditLog.objects.get(action="auth.login_failed").ip == "127.0.0.1"
