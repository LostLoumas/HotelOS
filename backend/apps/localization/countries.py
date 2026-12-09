"""Country profiles: capabilities and defaults only. Tax rates are data, never code."""

import re
from collections.abc import Callable
from dataclasses import dataclass

LOCALE_CHOICES = [
    ("pt-PT", "Português (Portugal)"),
    ("pt-AO", "Português (Angola)"),
    ("en", "English"),
]
LOCALES = tuple(code for code, _ in LOCALE_CHOICES)
COUNTRY_CHOICES = [("PT", "Portugal"), ("AO", "Angola")]


def valid_nif_pt(value: str) -> bool:
    if not re.fullmatch(r"[1-9]\d{8}", value):
        return False
    total = sum(
        int(digit) * weight for digit, weight in zip(value[:8], range(9, 1, -1), strict=True)
    )
    check = 11 - total % 11
    return int(value[8]) == (0 if check >= 10 else check)


def valid_nif_ao(value: str) -> bool:
    """Format check only. To be confirmed against AGT rules."""
    return bool(re.fullmatch(r"\d{10}|\d{9}[A-Z]{2}\d{3}", value))


@dataclass(frozen=True)
class CountryProfile:
    code: str
    name: str
    default_currency: str
    default_locale: str
    secondary_locales: tuple[str, ...]
    default_timezone: str
    tax_id_label: str
    tax_id_validator: Callable[[str], bool]
    tax_authority: str
    payment_methods: tuple[str, ...]
    fiscal_adapters: tuple[str, ...]
    guest_reporting: str | None


PROFILES = {
    "PT": CountryProfile(
        code="PT",
        name="Portugal",
        default_currency="EUR",
        default_locale="pt-PT",
        secondary_locales=("en",),
        default_timezone="Europe/Lisbon",
        tax_id_label="NIF",
        tax_id_validator=valid_nif_pt,
        tax_authority="Autoridade Tributária e Aduaneira",
        payment_methods=("card", "mb_way", "multibanco", "bank_transfer", "cash"),
        fiscal_adapters=("manual",),
        guest_reporting="SIBA",
    ),
    "AO": CountryProfile(
        code="AO",
        name="Angola",
        default_currency="AOA",
        default_locale="pt-AO",
        secondary_locales=("en",),
        default_timezone="Africa/Luanda",
        tax_id_label="NIF",
        tax_id_validator=valid_nif_ao,
        tax_authority="Administração Geral Tributária",
        payment_methods=("multicaixa_express", "qr", "bank_transfer", "tpa", "cash"),
        fiscal_adapters=("manual",),
        guest_reporting=None,
    ),
}


def normalise_tax_id(value: str) -> str:
    return re.sub(r"[\s.\-]", "", value).upper()
