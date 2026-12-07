"""Signed links that let a guest see bookings without an account."""

import uuid
from datetime import timedelta

from django.core import signing
from django.db.models import Max

from apps.availability.services import business_date
from apps.core.errors import DomainError

from .models import Reservation

SALT = "hotelos.booking-link"
EMAIL_LINK_SECONDS = 24 * 60 * 60
AFTER_DEPARTURE = timedelta(days=30)


def booking_token(reservation: Reservation) -> str:
    """For one booking, sent with its confirmation. Lasts until a month after departure."""
    return signing.dumps({"r": str(reservation.id)}, salt=SALT)


def email_token(hotel_id, email: str) -> str:
    """For every booking under one address, sent when asked for. Lasts a day."""
    return signing.dumps({"h": str(hotel_id), "e": email.lower()}, salt=SALT)


def reservations_for(hotel, token: str):
    invalid = DomainError("link_invalid", "This link is no longer valid.", status=403)
    try:
        data = signing.loads(token, salt=SALT)
        if "e" in data:
            signing.loads(token, salt=SALT, max_age=EMAIL_LINK_SECONDS)
    except signing.BadSignature:
        raise invalid from None
    recent = business_date(hotel) - AFTER_DEPARTURE
    queryset = Reservation.objects.filter(hotel=hotel).annotate(ends=Max("rooms__check_out"))
    if "r" in data:
        queryset = queryset.filter(id=uuid.UUID(data["r"]))
    elif data.get("h") == str(hotel.id):
        queryset = queryset.filter(guest__email__iexact=data["e"])
    else:
        raise invalid
    queryset = queryset.filter(ends__gte=recent)
    if "r" in data and not queryset.exists():
        raise invalid
    return queryset.order_by("-ends")
