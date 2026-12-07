"""The adapters this deployment may use.

EMIS (Multicaixa) is deliberately absent: it will be written from the specification EMIS
supplies at onboarding, not guessed.
"""

import json

from django.conf import settings

from .base import BadSignature, Intent, Provider, ProviderError
from .fake import FakeProvider
from .stripe_checkout import StripeProvider

__all__ = ["BadSignature", "Intent", "Provider", "ProviderError", "adapter", "available"]


def available(country_code: str) -> dict[str, type[Provider]]:
    classes = [StripeProvider]
    if settings.PAYMENTS_ALLOW_FAKE:
        classes.append(FakeProvider)
    return {c.key: c for c in classes if country_code in c.countries}


def adapter(account) -> Provider:
    classes = available(account.hotel.country_code)
    if account.provider not in classes:
        raise ProviderError(f"provider {account.provider} is not available")
    return classes[account.provider](account, json.loads(account.credentials or "{}"))
