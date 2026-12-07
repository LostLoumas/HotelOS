from datetime import timedelta

from django.conf import settings
from django.contrib.auth.hashers import make_password
from django.contrib.auth.password_validation import validate_password
from django.contrib.auth.tokens import default_token_generator
from django.core.cache import cache
from django.core.exceptions import ValidationError
from django.db import transaction
from django.utils import timezone
from django.utils.http import urlsafe_base64_decode

from apps.audit import services as audit
from apps.core import outbox
from apps.core.context import current
from apps.core.errors import DomainError
from apps.hotels import services as hotels
from apps.hotels.models import Hotel

from . import catalog, tokens, totp
from .models import Membership, Permission, Role, User, UserSession

OWNER = "owner"


def sync_catalog() -> None:
    Permission.objects.bulk_create(
        [Permission(code=code) for code in catalog.MATRIX], ignore_conflicts=True
    )


def seed_roles(hotel) -> None:
    sync_catalog()
    permissions = {p.code: p for p in Permission.objects.all()}
    for abbreviation, (code, pt, en) in catalog.ROLES.items():
        role, created = Role.objects.get_or_create(
            hotel=hotel,
            code=code,
            defaults={"name": {"pt-PT": pt, "en": en}, "is_system": True},
        )
        if created:  # never overwrite a hotel's own adjustments
            role.permissions.set([permissions[c] for c in catalog.role_permissions(abbreviation)])


def check_password_strength(password: str, user: User) -> None:
    try:
        validate_password(password, user)
    except ValidationError as error:
        raise DomainError(
            "validation_error",
            "Invalid input.",
            errors={"password": [item.code for item in error.error_list]},
        ) from None


@transaction.atomic
def bootstrap(email: str, full_name: str, password: str) -> User:
    if Hotel.objects.exists():
        raise DomainError("already_bootstrapped", "This installation already has a hotel.")
    hotel = hotels.create_hotel()
    seed_roles(hotel)
    check_password_strength(password, User(email=email, full_name=full_name))
    user = User.objects.create_user(email, password, full_name=full_name)
    Membership.objects.create(user=user, hotel=hotel, role=hotel.roles.get(code=OWNER))
    audit.record("accounts.bootstrapped", hotel_id=hotel.id, obj=user)
    return user


# ---- sign-in and sessions ------------------------------------------------------------------


def _failure_key(email: str) -> str:
    return f"login-failures:{tokens.digest(email)}"


def _register_failure(email: str, user: User | None, reason: str) -> None:
    key = _failure_key(email)
    cache.add(key, 0, settings.LOGIN_LOCKOUT_SECONDS)
    cache.incr(key)
    audit.record(
        "auth.login_failed",
        hotel_id=user.hotel_id if user else None,
        obj=user,
        changes={"reason": reason},
    )


def _use_totp(user: User, code: str) -> bool:
    """Accept a code once: the stored step only moves forward."""
    step = totp.matching_step(user.totp_secret, code)
    if step is None:
        return False
    return bool(
        User.objects.filter(pk=user.pk)
        .exclude(totp_last_step__gte=step)
        .update(totp_last_step=step)
    )


def login(email: str, password: str, otp: str, user_agent: str) -> tuple[UserSession, str]:
    email = email.strip().lower()
    if cache.get(_failure_key(email), 0) >= settings.LOGIN_MAX_FAILURES:
        raise DomainError("account_locked", "Too many attempts. Try again later.", status=429)
    user = User.objects.filter(email=email, is_active=True).first()
    if user is None:
        make_password(password)  # same cost as a real check, so timing reveals nothing
    if user is None or not user.check_password(password):
        _register_failure(email, user, "password")
        raise DomainError("invalid_credentials", "Wrong email or password.", status=401)
    if user.two_factor_enabled:
        if not otp:
            raise DomainError("otp_required", "Enter your authentication code.", status=401)
        if not _use_totp(user, otp):
            _register_failure(email, user, "otp")
            raise DomainError("otp_invalid", "Wrong authentication code.", status=401)
    cache.delete(_failure_key(email))
    secret = tokens.new_secret()
    session = UserSession.objects.create(
        user=user,
        refresh_hash=tokens.digest(secret),
        user_agent=user_agent[:300],
        ip=current.get().ip,
        expires_at=timezone.now() + timedelta(seconds=settings.REFRESH_TOKEN_SECONDS),
    )
    User.objects.filter(pk=user.pk).update(last_login=timezone.now())
    audit.record("auth.login", actor=user, hotel_id=user.hotel_id, obj=session)
    return session, f"{session.id}.{secret}"


def refresh(token: str) -> tuple[UserSession, str]:
    invalid = DomainError("session_revoked", "Sign in again.", status=401)
    session_id, _, secret = token.partition(".")
    with transaction.atomic():
        try:
            session = (
                UserSession.objects.select_for_update(of=("self",))
                .select_related("user")
                .filter(id=session_id)
                .first()
            )
        except ValidationError:
            session = None
        now = timezone.now()
        if (
            not session
            or session.revoked_at
            or session.expires_at <= now
            or not session.user.is_active
        ):
            raise invalid
        presented = tokens.digest(secret)
        if presented == session.refresh_hash:
            new = tokens.new_secret()
            session.previous_hash, session.refresh_hash = presented, tokens.digest(new)
            session.rotated_at = now
            session.expires_at = now + timedelta(seconds=settings.REFRESH_TOKEN_SECONDS)
            session.save()
            return session, f"{session.id}.{new}"
        grace = timedelta(seconds=settings.REFRESH_REUSE_GRACE_SECONDS)
        if presented == session.previous_hash and now - session.rotated_at <= grace:
            # Two tabs refreshing at once, not theft.
            raise DomainError("refresh_in_progress", "Retry shortly.", status=409)
        if presented != session.previous_hash:
            raise invalid  # never issued: do not let a guessed id end someone's session
        session.revoked_at = now
        session.save(update_fields=["revoked_at", "updated_at"])
        audit.record(
            "auth.refresh_reuse", hotel_id=session.user.hotel_id, obj=session, actor=session.user
        )
    raise invalid  # outside the transaction, so the revocation is kept


def revoke_sessions(user: User, keep=None) -> None:
    sessions = user.sessions.filter(revoked_at__isnull=True)
    if keep:
        sessions = sessions.exclude(pk=keep)
    sessions.update(revoked_at=timezone.now())


# ---- two-factor authentication -------------------------------------------------------------


def start_2fa(user: User) -> dict:
    if user.two_factor_enabled:
        raise DomainError("two_factor_already_enabled", status=409)
    user.totp_secret = totp.new_secret()
    user.save(update_fields=["totp_secret", "updated_at"])
    return {"secret": user.totp_secret, "otpauth_uri": totp.uri(user.totp_secret, user.email)}


@transaction.atomic
def confirm_2fa(user: User, code: str, session_id) -> None:
    if user.two_factor_enabled:
        raise DomainError("two_factor_already_enabled", status=409)
    if not user.totp_secret or not _use_totp(user, code):
        raise DomainError("otp_invalid", "Wrong authentication code.")
    user.totp_confirmed_at = timezone.now()
    user.save(update_fields=["totp_confirmed_at", "updated_at"])
    revoke_sessions(user, keep=session_id)  # they were opened without a second factor
    audit.record("auth.2fa_enabled", actor=user, hotel_id=user.hotel_id, obj=user)


def clear_2fa(user: User, actor=None) -> None:
    User.objects.filter(pk=user.pk).update(
        totp_secret="", totp_confirmed_at=None, totp_last_step=None
    )
    revoke_sessions(user)
    audit.record("auth.2fa_reset", actor=actor, hotel_id=user.hotel_id, obj=user)


# ---- passwords -----------------------------------------------------------------------------


def request_password_reset(email: str) -> None:
    user = User.objects.filter(email=email.strip().lower(), is_active=True).first()
    if user:
        outbox.publish("accounts.password_link", {"user_id": str(user.id), "kind": "reset"})


@transaction.atomic
def reset_password(uid: str, token: str, password: str) -> None:
    invalid = DomainError("reset_link_invalid", "This link is invalid or has expired.")
    try:
        user = User.objects.select_for_update().get(
            pk=urlsafe_base64_decode(uid).decode(), is_active=True
        )
    except (ValueError, ValidationError, User.DoesNotExist):
        raise invalid from None
    if not default_token_generator.check_token(user, token):
        raise invalid
    check_password_strength(password, user)
    user.set_password(password)
    user.save(update_fields=["password", "updated_at"])
    revoke_sessions(user)
    cache.delete(_failure_key(user.email))
    audit.record("auth.password_set", actor=user, hotel_id=user.hotel_id, obj=user)


# ---- staff and roles -----------------------------------------------------------------------


def _require_subset(actor: User, codes) -> None:
    """Nobody grants, or manages an account holding, a permission they do not have."""
    if not set(codes) <= actor.permission_codes:
        raise DomainError(
            "permission_escalation", "This needs permissions you do not hold.", status=403
        )


def _role_codes(role: Role) -> set[str]:
    return set(role.permissions.values_list("code", flat=True))


def _lock_hotel(hotel_id) -> None:
    Hotel.objects.select_for_update().get(pk=hotel_id)


@transaction.atomic
def invite_user(actor: User, email: str, full_name: str, role: Role, locale: str) -> Membership:
    _require_subset(actor, _role_codes(role))
    _lock_hotel(actor.hotel_id)
    email = email.strip().lower()
    if User.objects.filter(email=email).exists():
        raise DomainError("email_taken", "An account with this email exists.", status=409)
    user = User.objects.create_user(email, full_name=full_name, preferred_locale=locale)
    membership = Membership.objects.create(user=user, hotel_id=actor.hotel_id, role=role)
    outbox.publish("accounts.password_link", {"user_id": str(user.id), "kind": "invite"})
    audit.record(
        "user.invited",
        actor=actor,
        hotel_id=actor.hotel_id,
        obj=user,
        changes={"email": email, "role": role.code},
    )
    return membership


def _is_last_owner(membership: Membership) -> bool:
    if membership.role.code != OWNER:
        return False
    others = (
        Membership.objects.filter(
            hotel_id=membership.hotel_id, role__code=OWNER, is_active=True, user__is_active=True
        )
        .exclude(pk=membership.pk)
        .exclude(user__password__startswith="!")  # noqa: S106 - never signed up
    )
    return not others.exists()


@transaction.atomic
def update_user(actor: User, membership_id, data: dict) -> Membership:
    _lock_hotel(actor.hotel_id)
    membership = Membership.objects.select_related("user", "role").get(pk=membership_id)
    user = membership.user
    _require_subset(actor, _role_codes(membership.role))
    role = data.get("role", membership.role)
    is_active = data.get("is_active", membership.is_active)
    if role != membership.role or is_active != membership.is_active:
        if user.pk == actor.pk:
            raise DomainError("cannot_change_own_access", status=403)
        _require_subset(actor, _role_codes(role))
        if _is_last_owner(membership):
            raise DomainError("last_owner", "The hotel needs one active owner.", status=409)
    before = {
        "role": membership.role.code,
        "is_active": membership.is_active,
        "full_name": user.full_name,
        "preferred_locale": user.preferred_locale,
    }
    membership.role, membership.is_active = role, is_active
    membership.save()
    user.is_active = is_active
    user.full_name = data.get("full_name", user.full_name)
    user.preferred_locale = data.get("preferred_locale", user.preferred_locale)
    user.save(update_fields=["is_active", "full_name", "preferred_locale", "updated_at"])
    if not is_active:
        revoke_sessions(user)
    after = {
        "role": role.code,
        "is_active": is_active,
        "full_name": user.full_name,
        "preferred_locale": user.preferred_locale,
    }
    if changes := audit.diff(before, after):
        audit.record(
            "user.updated", actor=actor, hotel_id=actor.hotel_id, obj=user, changes=changes
        )
    return membership


@transaction.atomic
def reset_user_2fa(actor: User, membership: Membership) -> None:
    _require_subset(actor, _role_codes(membership.role))
    if membership.user_id == actor.pk:
        raise DomainError("cannot_change_own_access", status=403)
    clear_2fa(membership.user, actor=actor)


@transaction.atomic
def create_role(actor: User, code: str, name: dict, permissions: list[str]) -> Role:
    _require_subset(actor, permissions)
    _lock_hotel(actor.hotel_id)
    if Role.objects.filter(hotel_id=actor.hotel_id, code=code).exists():
        raise DomainError("role_code_taken", status=409)
    role = Role.objects.create(hotel_id=actor.hotel_id, code=code, name=name)
    role.permissions.set(Permission.objects.filter(code__in=permissions))
    audit.record(
        "role.created",
        actor=actor,
        hotel_id=actor.hotel_id,
        obj=role,
        changes={"permissions": sorted(permissions)},
    )
    return role


@transaction.atomic
def update_role(actor: User, role: Role, data: dict) -> Role:
    _lock_hotel(actor.hotel_id)
    before = _role_codes(role)
    if role.pk == actor.membership.role_id:
        raise DomainError("cannot_change_own_access", status=403)
    _require_subset(actor, before)
    if "permissions" in data:
        _require_subset(actor, data["permissions"])
        role.permissions.set(Permission.objects.filter(code__in=data["permissions"]))
    if "name" in data:
        role.name = data["name"]
    role.save()
    after = _role_codes(role)
    audit.record(
        "role.updated",
        actor=actor,
        hotel_id=actor.hotel_id,
        obj=role,
        changes={"added": sorted(after - before), "removed": sorted(before - after)},
    )
    return role
