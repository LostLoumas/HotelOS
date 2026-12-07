from django.db import transaction

from apps.audit import services as audit
from apps.core.errors import DomainError
from apps.localization.countries import PROFILES, normalise_tax_id

from .models import ExchangeRate, Hotel, HotelSettings

PROFILE_FIELDS = ("default_currency", "default_locale", "timezone")


def create_hotel() -> Hotel:
    hotel = Hotel.objects.create()
    HotelSettings.objects.create(hotel=hotel)
    return hotel


def _check_nif(country_code: str, nif: str) -> str:
    nif = normalise_tax_id(nif)
    if nif and not PROFILES[country_code].tax_id_validator(nif):
        raise DomainError("validation_error", "Invalid input.", errors={"nif": ["invalid_tax_id"]})
    return nif


def _defaults(country_code: str) -> dict:
    profile = PROFILES[country_code]
    return {
        "default_currency": profile.default_currency,
        "default_locale": profile.default_locale,
        "timezone": profile.default_timezone,
    }


def _locales(country_code: str) -> list[str]:
    profile = PROFILES[country_code]
    return [profile.default_locale, *profile.secondary_locales]


@transaction.atomic
def run_setup(hotel_id, data: dict, actor) -> Hotel:
    hotel = Hotel.objects.select_for_update().get(pk=hotel_id)
    if hotel.is_configured:
        raise DomainError("already_configured", "Setup has already run.", status=409)
    country = data["country_code"]
    values = {**_defaults(country), **{k: v for k, v in data.items() if v not in (None, "")}}
    values["nif"] = _check_nif(country, values.get("nif", ""))
    for field, value in values.items():
        setattr(hotel, field, value)
    hotel.save()
    HotelSettings.objects.filter(hotel=hotel).update(enabled_locales=_locales(country))
    audit.record("hotel.setup", actor=actor, hotel_id=hotel.id, obj=hotel, changes=values)
    return hotel


@transaction.atomic
def update_hotel(hotel_id, data: dict, actor) -> Hotel:
    hotel = Hotel.objects.select_for_update().get(pk=hotel_id)
    if not hotel.is_configured:
        raise DomainError("setup_required", "Run setup first.", status=409)
    data = dict(data)
    before = {field: getattr(hotel, field) for field in {*data, *PROFILE_FIELDS, "nif"}}
    country = data.get("country_code", hotel.country_code)
    if country != hotel.country_code:
        if hotel.status != Hotel.Status.SETUP:
            raise DomainError("country_locked", "The country can no longer change.", status=409)
        data = {**_defaults(country), "nif": "", **data}
        HotelSettings.objects.filter(hotel=hotel).update(enabled_locales=_locales(country))
    if "nif" in data:
        data["nif"] = _check_nif(country, data["nif"])
    for field, value in data.items():
        setattr(hotel, field, value)
    hotel.save()
    if changes := audit.diff(before, data):
        audit.record("hotel.updated", actor=actor, hotel_id=hotel.id, obj=hotel, changes=changes)
    return hotel


@transaction.atomic
def update_settings(hotel_id, data: dict, actor) -> HotelSettings:
    settings = (
        HotelSettings.objects.select_for_update().select_related("hotel").get(hotel_id=hotel_id)
    )
    locales = data.get("enabled_locales")
    default = settings.hotel.default_locale
    if locales is not None and default and default not in locales:
        raise DomainError(
            "validation_error",
            "Invalid input.",
            errors={"enabled_locales": ["must_include_default_locale"]},
        )
    before = {field: getattr(settings, field) for field in data}
    for field, value in data.items():
        setattr(settings, field, value)
    settings.save()
    if changes := audit.diff(before, data):
        audit.record(
            "hotel.settings_updated", actor=actor, hotel_id=hotel_id, obj=settings, changes=changes
        )
    return settings


@transaction.atomic
def add_exchange_rate(hotel_id, data: dict, actor) -> ExchangeRate:
    rate = ExchangeRate.objects.create(hotel_id=hotel_id, entered_by=actor, **data)
    audit.record("exchange_rate.added", actor=actor, hotel_id=hotel_id, obj=rate, changes=data)
    return rate
