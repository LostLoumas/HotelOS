"""What every payment gateway adapter provides. Booking code never sees an adapter."""

from collections.abc import Mapping
from dataclasses import dataclass, field

from apps.core.money import Money


class ProviderError(Exception):
    """The provider refused or could not be reached. The message is safe to log.

    `definitive` means the provider answered and nothing happened; otherwise the outcome is
    unknown and the request must not be repeated under a new key.
    """

    def __init__(self, message: str, definitive: bool = False):
        super().__init__(message)
        self.definitive = definitive


class BadSignature(ProviderError):
    pass


@dataclass(frozen=True)
class Intent:
    payment_id: str
    amount: Money
    method: str
    description: str
    locale: str
    return_url: str
    cancel_url: str
    email: str = ""


@dataclass(frozen=True)
class ProviderAction:
    """What the payer does next: redirect, show_reference, show_qr,
    wait_for_phone_approval or none."""

    type: str
    provider_ref: str
    data: dict = field(default_factory=dict)


@dataclass(frozen=True)
class ProviderStatus:
    status: str  # pending, processing, paid, failed or expired
    amount: Money | None = None


@dataclass(frozen=True)
class VerifiedEvent:
    external_id: str
    event_type: str
    kind: str  # payment, refund or other
    object_ref: str = ""


@dataclass(frozen=True)
class RefundResult:
    provider_ref: str
    status: str  # processing, succeeded or failed


class Provider:
    key: str
    methods: frozenset[str]
    currencies: frozenset[str]
    countries: frozenset[str]
    credential_fields: tuple[str, ...] = ()

    def __init__(self, account, credentials: dict):
        self.account, self.credentials = account, credentials

    def check_credentials(self, mode: str) -> bool:
        return all(self.credentials.get(name) for name in self.credential_fields)

    def create_payment(self, intent: Intent) -> ProviderAction:
        raise NotImplementedError

    def fetch_status(self, provider_ref: str) -> ProviderStatus:
        raise NotImplementedError

    def cancel(self, provider_ref: str) -> bool:
        """Stop an unfinished payment. False if it can no longer be stopped."""
        return False

    def verify_webhook(self, headers: Mapping, body: bytes) -> VerifiedEvent:
        raise NotImplementedError

    def refund(self, provider_ref: str, amount: Money, key: str) -> RefundResult:
        raise NotImplementedError

    def fetch_refund(self, refund_ref: str) -> RefundResult:
        raise NotImplementedError
