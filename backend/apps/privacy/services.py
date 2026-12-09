from datetime import timedelta

from django.db import transaction
from django.db.models import Q
from django.utils import timezone

from apps.audit import services as audit
from apps.availability import services as availability
from apps.core.errors import DomainError
from apps.guests.models import Guest, GuestDocument
from apps.hotels.models import Hotel
from apps.invoicing.models import FiscalDocument
from apps.payments import services as folios
from apps.payments.models import Folio
from apps.reservations.models import (
    CHANGEABLE,
    Reservation,
    ReservationNote,
    ReservationRoom,
    Status,
)

from .models import DataRequest

# A month to answer. The legal period for the hotel's country is for its adviser to confirm.
ANSWER_WITHIN = timedelta(days=30)
ACTIVE = (*CHANGEABLE, Status.CHECKED_IN)


def open_request(guest: Guest, kind: str, actor) -> DataRequest:
    request = DataRequest.objects.create(
        hotel_id=guest.hotel_id,
        guest=guest,
        type=kind,
        due_on=availability.business_date(guest.hotel) + ANSWER_WITHIN,
    )
    audit.record(f"privacy.{kind}_requested", actor=actor, hotel_id=guest.hotel_id, obj=guest)
    return request


def _locked(hotel_id, pk) -> DataRequest:
    request = DataRequest.objects.select_for_update().filter(pk=pk, hotel_id=hotel_id).first()
    if not request:
        raise DomainError("not_found", "Request not found.", status=404)
    if request.status != DataRequest.Status.OPEN:
        raise DomainError("invalid_status", "The request is closed.", status=409)
    return request


def _close(request: DataRequest, status: str, note: str, actor) -> None:
    request.status = status
    request.outcome_note = note[:1000]
    request.resolved_by, request.resolved_at = actor, timezone.now()
    request.save()
    audit.record(
        f"privacy.{request.type}_{status}",
        actor=actor,
        hotel_id=request.hotel_id,
        obj=request.guest,
    )


@transaction.atomic
def resolve(hotel_id, pk, status: str, note: str, actor) -> DataRequest:
    request = _locked(hotel_id, pk)
    if status == DataRequest.Status.REFUSED and not note.strip():
        raise DomainError("reason_required", "Say why the request is refused.")
    _close(request, status, note, actor)
    return request


def _lines(guest: Guest):
    return ReservationRoom.objects.filter(
        Q(reservation__guest=guest) | Q(occupants__guest=guest)
    ).distinct()


def export(guest: Guest, actor) -> dict:
    """Everything held about one person, in a form they can read."""
    booked = Reservation.objects.filter(guest=guest).prefetch_related("notes", "rooms")
    data = {
        "exported_at": timezone.now().isoformat(),
        "guest": {
            field: str(getattr(guest, field) or "")
            for field in (
                "full_name",
                "surname",
                "given_name",
                "email",
                "phone",
                "nationality",
                "residence_country",
                "residence_place",
                "birth_date",
                "birth_place",
                "nif",
                "address",
                "preferred_locale",
            )
        },
        "identity_documents": [
            {
                "type": d.type,
                "number": d.number,
                "issuing_country": d.issuing_country,
                "expires_on": str(d.expires_on or ""),
            }
            for d in guest.documents.all()
        ],
        "stays": [
            {
                "reference": line.reservation.reference,
                "room_type": line.category.name,
                "check_in": line.check_in.isoformat(),
                "check_out": line.check_out.isoformat(),
                "status": line.status,
            }
            for line in _lines(guest).select_related("reservation", "category")
        ],
        "bookings_made": [
            {
                "reference": r.reference,
                "special_requests": r.special_requests,
                "terms_accepted_at": str(r.terms_accepted_at or ""),
                "staff_notes": [n.body for n in r.notes.all()],
                "bill": _bill(r),
            }
            for r in booked
        ],
    }
    audit.record("privacy.exported", actor=actor, hotel_id=guest.hotel_id, obj=guest)
    return data


def _bill(reservation: Reservation) -> list[dict]:
    return [
        {
            "currency": folio.currency,
            "charges": [
                {"date": c.service_date.isoformat(), "type": c.type, "amount": str(c.gross)}
                for c in folio.charges.all()
            ],
            "payments": [
                {"method": p.method, "amount": str(p.amount), "status": p.status}
                for p in folio.payments.all()
            ],
            "invoices": [
                {"number": d.provider_number, "type": d.type, "customer": d.customer}
                for d in FiscalDocument.objects.filter(folio=folio)
            ],
        }
        for folio in Folio.objects.filter(reservation=reservation)
    ]


@transaction.atomic
def anonymise(hotel_id, pk, actor) -> DataRequest:
    """Erase the person while keeping the books: money records and invoices stay as they are."""
    request = _locked(hotel_id, pk)
    if request.type != DataRequest.Type.ERASURE:
        raise DomainError("invalid_status", "This is not an erasure request.", status=409)
    guest = Guest.objects.select_for_update().get(pk=request.guest_id)
    if _lines(guest).filter(status__in=ACTIVE).exists():
        raise DomainError("guest_has_stay", "The guest still has a booking.", status=409)
    booked = Reservation.objects.filter(guest=guest)
    if any(folios.balance(f) for f in Folio.objects.filter(reservation__in=booked)):
        raise DomainError("balance_due", "Settle the guest's bills first.", status=409)
    invoices = FiscalDocument.objects.filter(folio__reservation__in=booked).count()

    guest.documents.all().delete()
    ReservationNote.objects.filter(reservation__in=booked).delete()
    booked.update(special_requests="", updated_at=timezone.now())
    guest.full_name = "Anonymised guest"
    for field in (
        "surname",
        "given_name",
        "email",
        "phone",
        "nationality",
        "residence_country",
        "residence_place",
        "birth_place",
        "nif",
        "preferred_locale",
    ):
        setattr(guest, field, "")
    guest.birth_date, guest.address = None, {}
    guest.anonymised_at = timezone.now()
    guest.save()
    kept = f"{invoices} invoice record(s) kept unchanged. " if invoices else ""
    _close(request, DataRequest.Status.DONE, f"{kept}Anonymised.", actor)
    return request


def purge_documents() -> int:
    """Delete identity documents past the hotel's retention period.

    There is no default period: nothing is deleted until the hotel sets one.
    """
    deleted = 0
    for hotel in Hotel.objects.filter(settings__retention_days_documents__isnull=False):
        days = hotel.settings.retention_days_documents
        cutoff = availability.business_date(hotel) - timedelta(days=days)
        needed = ReservationRoom.objects.filter(hotel=hotel).filter(
            Q(status__in=ACTIVE) | Q(check_out__gte=cutoff)
        )
        stale = (
            GuestDocument.objects.filter(hotel=hotel, created_at__date__lt=cutoff)
            .exclude(guest__reservations__rooms__in=needed)
            .exclude(guest__stays__line__in=needed)
        )
        count, _ = GuestDocument.objects.filter(pk__in=stale.values("pk")).delete()
        if count:
            audit.record("privacy.documents_purged", hotel_id=hotel.id, changes={"count": count})
        deleted += count
    return deleted
