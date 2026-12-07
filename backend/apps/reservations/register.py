"""The foreign-guest register.

This is a working list to enter into the authority's own system (SIBA in Portugal). It is not
the authority's upload file: that format is not published in full, so it is not guessed.
"""

from datetime import date
from zoneinfo import ZoneInfo

from django.db.models import Q

from apps.guests.models import Guest

from .models import RoomGuest

COLUMNS = [
    "surname",
    "given_names",
    "nationality",
    "birth_date",
    "birth_place",
    "document_type",
    "document_number",
    "document_country",
    "residence_country",
    "residence_place",
    "arrival",
    "departure",
    "missing",
]
# Everything the SIBA form asks for, except the places of birth and residence, which it
# leaves optional.
REQUIRED = ("nationality", "birth_date", "residence_country")


def missing(guest: Guest) -> list[str]:
    gaps = [field for field in REQUIRED if not getattr(guest, field)]
    if not guest.documents.all():
        gaps.append("document")
    return gaps


def _names(guest: Guest) -> tuple[str, str]:
    if guest.surname:
        return guest.surname, guest.given_name
    given, _, surname = guest.full_name.strip().rpartition(" ")
    return surname, given


def _cell(value) -> str:
    """Spreadsheets must not read a guest's text as a formula."""
    text = "" if value is None else str(value)
    return f"'{text}" if text.startswith(("=", "+", "-", "@", "\t", "\r")) else text


def rows(hotel, start: date, end: date) -> list[dict]:
    zone = ZoneInfo(hotel.timezone or "UTC")
    period = (start, end)
    occupants = (
        RoomGuest.objects.filter(line__hotel=hotel, line__arrived_at__isnull=False)
        .filter(Q(line__arrived_at__date__range=period) | Q(line__departed_at__date__range=period))
        .exclude(guest__nationality__iexact=hotel.country_code)
        .select_related("guest", "line")
        .prefetch_related("guest__documents")
        .order_by("line__arrived_at", "id")
    )
    result = []
    for occupant in occupants:
        guest, line = occupant.guest, occupant.line
        surname, given = _names(guest)
        document = next(iter(guest.documents.all()), None)
        departure = line.departed_at.astimezone(zone).date() if line.departed_at else line.check_out
        values = [
            surname,
            given,
            guest.nationality,
            guest.birth_date,
            guest.birth_place,
            document.type if document else "",
            document.number if document else "",
            document.issuing_country if document else "",
            guest.residence_country,
            guest.residence_place,
            line.arrived_at.astimezone(zone).date(),
            departure,
            " ".join(missing(guest)),
        ]
        result.append({key: _cell(v) for key, v in zip(COLUMNS, values, strict=True)})
    return result
