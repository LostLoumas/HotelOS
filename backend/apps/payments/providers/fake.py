"""A pretend gateway for development and tests. No money moves.

The outcome is chosen on a test page and delivered as a signed webhook, so the same code path
runs as with a real provider.
"""

import hashlib
import hmac
import json

from apps.core.money import Money

from .base import (
    BadSignature,
    Intent,
    Provider,
    ProviderAction,
    ProviderStatus,
    RefundResult,
    VerifiedEvent,
)

SIGNATURE_HEADER = "X-Fake-Signature"
ACTIONS = {
    "card": "redirect",
    "mb_way": "wait_for_phone_approval",
    "multicaixa_express": "wait_for_phone_approval",
    "multibanco": "show_reference",
    "qr": "show_qr",
}


def sign(secret: str, body: bytes) -> str:
    return hmac.new(secret.encode(), body, hashlib.sha256).hexdigest()


class FakeProvider(Provider):
    key = "fake"
    methods = frozenset(ACTIONS)
    currencies = frozenset({"EUR", "AOA"})
    countries = frozenset({"PT", "AO"})

    def create_payment(self, intent: Intent) -> ProviderAction:
        ref = f"fake_{intent.payment_id}"
        page = f"{intent.return_url}&simulate=1"
        return ProviderAction(ACTIONS[intent.method], ref, {"url": page, "test": True})

    def _payment(self, provider_ref):
        return self.account.payments.get(provider_ref=provider_ref)

    def fetch_status(self, provider_ref: str) -> ProviderStatus:
        payment = self._payment(provider_ref)
        outcome = payment.instructions.get("fake_outcome", "pending")
        amount = Money(payment.instructions.get("fake_amount", payment.amount), payment.currency)
        return ProviderStatus(outcome, amount)

    def cancel(self, provider_ref: str) -> bool:
        return self._payment(provider_ref).instructions.get("fake_outcome") is None

    def verify_webhook(self, headers, body: bytes) -> VerifiedEvent:
        expected = sign(self.credentials["webhook_secret"], body)
        if not hmac.compare_digest(headers.get(SIGNATURE_HEADER, ""), expected):
            raise BadSignature("bad signature")
        data = json.loads(body)
        return VerifiedEvent(data["id"], data["type"], data["kind"], data["ref"])

    def refund(self, provider_ref: str, amount: Money, key: str) -> RefundResult:
        return RefundResult(f"fake_refund_{key}", "succeeded")

    def fetch_refund(self, refund_ref: str) -> RefundResult:
        return RefundResult(refund_ref, "succeeded")
