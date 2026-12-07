"""Online booking opens only when the hotel passes the go-live checklist."""

from django.db import transaction

from apps.audit import services as audit
from apps.availability.services import business_date
from apps.core.errors import DomainError
from apps.hotels.models import Hotel
from apps.payments import services as payments
from apps.pricing.models import RateRule
from apps.rooms.models import Room
from apps.taxation.models import TaxRate

from .models import SiteContent


def content_for(hotel) -> SiteContent:
    return SiteContent.objects.get_or_create(hotel=hotel)[0]


def payment_options(content: SiteContent, currency: str = "") -> list[str]:
    """What this hotel accepts online for a currency: its own choices and connected providers."""
    options = sorted(
        payments.online_methods(content.hotel, currency or content.hotel.default_currency)
    )
    if content.pay_at_hotel:
        options.append("at_hotel")
    if content.bank_transfer and content.bank_details.strip():
        options.append("bank_transfer")
    return options


_checks: dict = {}


def register_check(code: str):
    """Let a module above this one add an item to the go-live checklist."""

    def register(function):
        _checks[code] = function
        return function

    return register


def _written(text: dict, locales) -> bool:
    portuguese = bool(text.get("pt-PT") or text.get("pt-AO"))
    english = bool(text.get("en"))
    return portuguese and (english or "en" not in locales)


def checklist(hotel) -> list[dict]:
    content = content_for(hotel)
    today = business_date(hotel)
    sellable = Room.objects.filter(
        hotel=hotel,
        service_state=Room.ServiceState.IN_SERVICE,
        category__is_published=True,
        category__in=RateRule.objects.filter(
            hotel=hotel, rate_plan__is_active=True, rate_plan__is_public=True
        ).values("category"),
    )
    verified_tax = TaxRate.objects.filter(
        hotel=hotel,
        category__code="accommodation",
        verified_at__isnull=False,
        valid_from__lte=today,
        jurisdiction__country_code=hotel.country_code,
        jurisdiction__municipality__in=["", hotel.municipality.strip()],
    ).exclude(valid_to__lt=today)
    locales = hotel.settings.enabled_locales
    results = {
        "contact": bool(hotel.name and hotel.email),
        "rooms": sellable.exists(),
        "tax": verified_tax.exists(),
        "payment": bool(payment_options(content)),
        "legal": _written(content.privacy_policy, locales) and _written(content.terms, locales),
    }
    results.update({code: check(hotel) for code, check in _checks.items()})
    return [{"code": code, "ok": ok} for code, ok in results.items()]


@transaction.atomic
def set_live(hotel_id, live: bool, actor) -> Hotel:
    hotel = Hotel.objects.select_for_update().get(pk=hotel_id)
    if live and not (hotel.is_configured and all(item["ok"] for item in checklist(hotel))):
        raise DomainError("not_ready", "The go-live checklist is not complete.", status=409)
    status = Hotel.Status.LIVE if live else Hotel.Status.SETUP
    if hotel.status != status:
        audit.record(
            "hotel.status_changed",
            actor=actor,
            hotel_id=hotel.id,
            obj=hotel,
            changes={"from": hotel.status, "to": status},
        )
        hotel.status = status
        hotel.save(update_fields=["status", "updated_at"])
    return hotel
