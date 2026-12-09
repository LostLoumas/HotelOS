from django.conf import settings
from django.contrib.auth.base_user import AbstractBaseUser, BaseUserManager
from django.db import models
from django.utils.functional import cached_property

from apps.core.crypto import EncryptedTextField
from apps.core.models import BaseModel
from apps.localization.countries import LOCALE_CHOICES


class UserManager(BaseUserManager):
    def create_user(self, email, password=None, **fields):
        user = self.model(email=email.strip().lower(), **fields)
        if password:
            user.set_password(password)
        else:
            user.set_unusable_password()
        user.save(using=self._db)
        return user

    def get_by_natural_key(self, email):
        return self.get(email=email.strip().lower())


class User(BaseModel, AbstractBaseUser):
    email = models.EmailField(unique=True)
    full_name = models.CharField(max_length=200)
    preferred_locale = models.CharField(max_length=5, choices=LOCALE_CHOICES, default="pt-PT")
    is_active = models.BooleanField(default=True)
    totp_secret = EncryptedTextField(blank=True)
    totp_confirmed_at = models.DateTimeField(null=True, blank=True)
    totp_last_step = models.BigIntegerField(null=True, blank=True)

    USERNAME_FIELD = "email"
    REQUIRED_FIELDS = ["full_name"]
    objects = UserManager()

    class Meta:
        constraints = [
            models.CheckConstraint(
                condition=models.Q(email=models.functions.Lower("email")), name="user_email_lower"
            )
        ]

    def __str__(self):
        return self.email

    @cached_property
    def membership(self):
        return (
            self.memberships.filter(is_active=True)
            .select_related("role", "hotel")
            .order_by("id")
            .first()
        )

    @property
    def hotel(self):
        return self.membership.hotel if self.membership else None

    @property
    def hotel_id(self):
        return self.membership.hotel_id if self.membership else None

    @cached_property
    def permission_codes(self) -> frozenset[str]:
        if not self.is_active or not self.membership:
            return frozenset()
        return frozenset(self.membership.role.permissions.values_list("code", flat=True))

    @property
    def two_factor_enabled(self) -> bool:
        return self.totp_confirmed_at is not None

    @property
    def must_set_up_2fa(self) -> bool:
        return not self.two_factor_enabled and bool(
            self.permission_codes & set(settings.REQUIRE_2FA_PERMISSIONS)
        )


class UserSession(BaseModel):
    user = models.ForeignKey(User, on_delete=models.CASCADE, related_name="sessions")
    refresh_hash = models.CharField(max_length=64)
    previous_hash = models.CharField(max_length=64, blank=True)
    rotated_at = models.DateTimeField(null=True)
    user_agent = models.CharField(max_length=300, blank=True)
    ip = models.GenericIPAddressField(null=True)
    expires_at = models.DateTimeField()
    revoked_at = models.DateTimeField(null=True)

    def __str__(self):
        return f"{self.user_id} {self.id}"


class Permission(BaseModel):
    code = models.CharField(max_length=60, unique=True)

    def __str__(self):
        return self.code


class Role(BaseModel):
    hotel = models.ForeignKey("hotels.Hotel", on_delete=models.CASCADE, related_name="roles")
    code = models.SlugField(max_length=40)
    name = models.JSONField()
    is_system = models.BooleanField(default=False)
    permissions = models.ManyToManyField(Permission, related_name="roles")

    class Meta:
        constraints = [models.UniqueConstraint(fields=["hotel", "code"], name="role_hotel_code")]

    def __str__(self):
        return self.code


class Membership(BaseModel):
    user = models.ForeignKey(User, on_delete=models.PROTECT, related_name="memberships")
    hotel = models.ForeignKey("hotels.Hotel", on_delete=models.PROTECT, related_name="memberships")
    role = models.ForeignKey(Role, on_delete=models.PROTECT, related_name="memberships")
    is_active = models.BooleanField(default=True)

    class Meta:
        constraints = [
            models.UniqueConstraint(fields=["user", "hotel"], name="membership_user_hotel")
        ]

    def __str__(self):
        return f"{self.user_id} @ {self.hotel_id}"
