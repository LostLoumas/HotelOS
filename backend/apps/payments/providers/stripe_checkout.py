"""Stripe Checkout (hosted page): card, MB WAY and Multibanco, in euros.

Card details are typed on Stripe's pages and never reach HotelOS. Written against the
documented API and the official library; it still has to be proven in the hotel's own Stripe
sandbox before going live.
"""

import time
from decimal import Decimal

import stripe

from apps.core.money import Money

from .base import (
    BadSignature,
    Intent,
    Provider,
    ProviderAction,
    ProviderError,
    ProviderStatus,
    RefundResult,
    VerifiedEvent,
)

# Stripe allows 30 minutes to 24 hours.
SESSION_SECONDS = 31 * 60
REFUND_STATUS = {"succeeded": "succeeded", "failed": "failed", "canceled": "failed"}


def _cents(amount: Decimal) -> int:
    return int(amount * 100)


class StripeProvider(Provider):
    key = "stripe"
    methods = frozenset({"card", "mb_way", "multibanco"})
    currencies = frozenset({"EUR"})
    countries = frozenset({"PT"})
    credential_fields = ("secret_key", "webhook_secret")

    def check_credentials(self, mode: str) -> bool:
        key_mode = "test" if mode == "sandbox" else "live"
        secret = self.credentials.get("secret_key", "")
        # A test key must never be taken for a live one, nor the reverse.
        return secret.startswith((f"sk_{key_mode}_", f"rk_{key_mode}_")) and self.credentials.get(
            "webhook_secret", ""
        ).startswith("whsec_")

    @property
    def client(self) -> stripe.StripeClient:
        return stripe.StripeClient(self.credentials["secret_key"], max_network_retries=2)

    def _call(self, function, *args, **kwargs):
        try:
            return function(*args, **kwargs)
        except stripe.StripeError as error:
            raise ProviderError(
                f"stripe: {type(error).__name__} {error.code or ''}",
                definitive=isinstance(
                    error, stripe.InvalidRequestError | stripe.AuthenticationError
                ),
            ) from None

    def create_payment(self, intent: Intent) -> ProviderAction:
        params = {
            "mode": "payment",
            "allowed_payment_method_types": [intent.method],
            "line_items": [
                {
                    "quantity": 1,
                    "price_data": {
                        "currency": intent.amount.currency.lower(),
                        "unit_amount": _cents(intent.amount.amount),
                        "product_data": {"name": intent.description},
                    },
                }
            ],
            "client_reference_id": intent.payment_id,
            "metadata": {"payment_id": intent.payment_id},
            "success_url": intent.return_url,
            "cancel_url": intent.cancel_url,
            "expires_at": int(time.time()) + SESSION_SECONDS,
            "locale": "en" if intent.locale == "en" else "pt",
        }
        if intent.email:
            params["customer_email"] = intent.email
        session = self._call(
            self.client.v1.checkout.sessions.create,
            params,
            {"idempotency_key": f"payment-{intent.payment_id}"},
        )
        return ProviderAction("redirect", session.id, {"url": session.url})

    def _session(self, ref: str):
        return self._call(
            self.client.v1.checkout.sessions.retrieve, ref, {"expand": ["payment_intent"]}
        )

    def fetch_status(self, provider_ref: str) -> ProviderStatus:
        session = self._session(provider_ref)
        amount = Money(Decimal(session.amount_total) / 100, session.currency.upper())
        if session.payment_status == "paid":
            return ProviderStatus("paid", amount)
        if session.status == "expired":
            return ProviderStatus("expired", amount)
        if session.status == "complete":
            # A Multibanco voucher waiting to be paid, unless Stripe has given up on it.
            intent = session.payment_intent
            failed = intent and intent.status in ("requires_payment_method", "canceled")
            return ProviderStatus("failed" if failed else "processing", amount)
        return ProviderStatus("pending", amount)

    def cancel(self, provider_ref: str) -> bool:
        try:
            self._call(self.client.v1.checkout.sessions.expire, provider_ref)
        except ProviderError:
            return False
        return True

    def verify_webhook(self, headers, body: bytes) -> VerifiedEvent:
        try:
            event = stripe.Webhook.construct_event(
                body, headers.get("Stripe-Signature"), self.credentials["webhook_secret"]
            )
        except (ValueError, stripe.SignatureVerificationError):
            raise BadSignature("bad signature") from None
        kind = "other"
        if event.type.startswith("checkout.session."):
            kind = "payment"
        elif event.type.startswith("refund."):
            kind = "refund"
        return VerifiedEvent(event.id, event.type, kind, event.data.object.id)

    def refund(self, provider_ref: str, amount: Money, key: str) -> RefundResult:
        intent = self._session(provider_ref).payment_intent
        if not intent:
            raise ProviderError("stripe: no payment to refund")
        refund = self._call(
            self.client.v1.refunds.create,
            {"payment_intent": intent.id, "amount": _cents(amount.amount)},
            {"idempotency_key": f"refund-{key}"},
        )
        return RefundResult(refund.id, REFUND_STATUS.get(refund.status, "processing"))

    def fetch_refund(self, refund_ref: str) -> RefundResult:
        refund = self._call(self.client.v1.refunds.retrieve, refund_ref)
        return RefundResult(refund.id, REFUND_STATUS.get(refund.status, "processing"))
