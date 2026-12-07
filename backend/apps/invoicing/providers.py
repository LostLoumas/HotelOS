"""Adapters to certified invoicing software.

No real provider is integrated yet: `manual` records documents issued in the hotel's certified
software, and `fake` exists for development.
"""

from dataclasses import dataclass

from django.conf import settings


class Rejected(Exception):
    """The software refused the document: nothing was issued."""


class NoAnswer(Exception):
    """Sent, outcome unknown."""


@dataclass(frozen=True)
class Issued:
    number: str
    series: str = ""
    atcud: str = ""
    qr_payload: str = ""
    certification_ref: str = ""


class FiscalProvider:
    key: str
    automatic = True  # False: a person issues elsewhere and records the result
    saft = False

    def __init__(self, config):
        self.config = config

    def issue(self, draft: dict, key: str) -> Issued:
        raise NotImplementedError

    def find_by_key(self, key: str) -> Issued | None:
        raise NotImplementedError

    def export_saft(self, start, end) -> bytes:
        raise NotImplementedError


class Manual(FiscalProvider):
    key = "manual"
    automatic = False


class Fake(FiscalProvider):
    key = "fake"

    def issue(self, draft: dict, key: str) -> Issued:
        series = "TEST-NC" if draft["type"] == "credit_note" else "TEST-FT"
        return Issued(
            number=f"{series}/{key[-12:]}",
            series=series,
            certification_ref="TEST DOCUMENT, NOT A VALID INVOICE",
        )

    def find_by_key(self, key: str) -> Issued | None:
        return None


def available() -> dict[str, type[FiscalProvider]]:
    classes = [Manual] + ([Fake] if settings.FISCAL_ALLOW_FAKE else [])
    return {c.key: c for c in classes}
