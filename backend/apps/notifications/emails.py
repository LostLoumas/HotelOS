"""Guest emails, in the language the booking was made in."""

from decimal import Decimal
from zoneinfo import ZoneInfo

from django.conf import settings
from django.core.mail import EmailMessage

from apps.core import outbox
from apps.hotels.models import Hotel
from apps.payments.models import Payment
from apps.reservations import links
from apps.reservations.models import Reservation, Status
from apps.website import services as website

MONTHS = "Jan Feb Mar Apr May Jun Jul Aug Sep Oct Nov Dec".split()

TEXT = {
    "pt": {
        "confirmed": "Reserva {reference} confirmada",
        "awaiting_payment": "Reserva {reference}: aguarda pagamento",
        "cancelled": "Reserva {reference} cancelada",
        "hello": "Olá {name},",
        "intro_confirmed": "A sua reserva em {hotel} está confirmada.",
        "intro_awaiting_payment": "Recebemos o seu pedido de reserva em {hotel}.",
        "intro_cancelled": "A sua reserva em {hotel} foi cancelada.",
        "intro_expired": "A sua reserva em {hotel} foi cancelada porque não recebemos o "
        "pagamento no prazo.",
        "stay": "{room}: {check_in} a {check_out}, {guests} hóspede(s)",
        "total": "Total: {amount}",
        "transfer": "Para confirmar, transfira {amount} até {due}, indicando a referência "
        "{reference}:",
        "at_hotel": "O pagamento é feito no hotel.",
        "pay_online": "Para confirmar, conclua o pagamento online até {due}.",
        "received_subject": "Pagamento recebido: reserva {reference}",
        "received_body": "Recebemos o seu pagamento de {amount} para a reserva {reference}.",
        "not_fiscal": "Esta mensagem não é uma fatura.",
        "failed_subject": "Pagamento não concluído: reserva {reference}",
        "failed_body": "O pagamento de {amount} para a reserva {reference} não foi concluído. "
        "Pode tentar novamente através da sua reserva.",
        "manage": "Ver ou cancelar a reserva:\n{link}",
        "view": "Ver a reserva:\n{link}",
        "penalty": "Taxa de cancelamento: {amount}",
        "link_subject": "As suas reservas em {hotel}",
        "link_body": "Para ver as suas reservas, abra esta ligação nas próximas 24 horas:\n{link}"
        "\n\nSe não fez este pedido, ignore esta mensagem.",
    },
    "en": {
        "confirmed": "Booking {reference} confirmed",
        "awaiting_payment": "Booking {reference}: payment needed",
        "cancelled": "Booking {reference} cancelled",
        "hello": "Hello {name},",
        "intro_confirmed": "Your booking at {hotel} is confirmed.",
        "intro_awaiting_payment": "We have your booking request for {hotel}.",
        "intro_cancelled": "Your booking at {hotel} has been cancelled.",
        "intro_expired": "Your booking at {hotel} was cancelled because payment did not arrive "
        "in time.",
        "stay": "{room}: {check_in} to {check_out}, {guests} guest(s)",
        "total": "Total: {amount}",
        "transfer": "To confirm it, transfer {amount} by {due}, quoting {reference}:",
        "at_hotel": "You pay at the hotel.",
        "pay_online": "To confirm it, finish your online payment by {due}.",
        "received_subject": "Payment received: booking {reference}",
        "received_body": "We received your payment of {amount} for booking {reference}.",
        "not_fiscal": "This message is not an invoice.",
        "failed_subject": "Payment not completed: booking {reference}",
        "failed_body": "Your payment of {amount} for booking {reference} did not go through. "
        "You can try again from your booking.",
        "manage": "View or cancel your booking:\n{link}",
        "view": "View your booking:\n{link}",
        "penalty": "Cancellation fee: {amount}",
        "link_subject": "Your bookings at {hotel}",
        "link_body": "To see your bookings, open this link within 24 hours:\n{link}"
        "\n\nIf you did not ask for this, ignore this message.",
    },
}


def _language(locale: str) -> str:
    return "en" if locale == "en" else "pt"


def _day(value, language: str) -> str:
    if language == "en":
        return f"{value.day} {MONTHS[value.month - 1]} {value.year}"
    return value.strftime("%d/%m/%Y")


def _money(amount: Decimal, currency: str, language: str) -> str:
    if language == "en":
        return f"{currency} {amount:,.2f}"
    return f"{amount:,.2f}".translate(str.maketrans(",.", " ,")) + f" {currency}"


def _translated(value: dict, locale: str) -> str:
    return (
        value.get(locale)
        or (locale == "pt-AO" and value.get("pt-PT"))
        or value.get("pt-PT")
        or value.get("en")
        or next(iter(value.values()), "")
    )


def _link(locale: str, token: str) -> str:
    # In the fragment, so the token does not reach web server logs.
    return f"{settings.FRONTEND_URL}/{locale}/booking/manage#token={token}"


def _send(hotel: Hotel, to: str, subject: str, parts: list[str]) -> None:
    EmailMessage(
        subject,
        "\n\n".join([*parts, hotel.name]),
        None,
        [to],
        reply_to=[hotel.email] if hotel.email else None,
    ).send()


@outbox.handler("reservation.email")
def send_reservation_email(payload: dict) -> None:
    reservation = (
        Reservation.objects.select_related("guest", "hotel")
        .filter(id=payload["reservation_id"])
        .first()
    )
    if not reservation or not reservation.guest.email:
        return
    kind = payload["kind"]
    # A newer state has its own email: do not send news that is already wrong.
    if reservation.status != kind:
        return
    hotel, locale = reservation.hotel, reservation.locale
    language = _language(locale)
    text = TEXT[language]
    lines = list(reservation.rooms.select_related("category").prefetch_related("snapshots"))
    prices = [list(line.snapshots.all())[-1] for line in lines]
    total = sum((p.total for p in prices), Decimal(0))
    stays = "\n".join(
        text["stay"].format(
            room=_translated(line.category.name, locale),
            check_in=_day(line.check_in, language),
            check_out=_day(line.check_out, language),
            guests=line.adults + len(line.children_ages),
        )
        for line in lines
    )
    intro = "intro_" + kind
    if kind == Status.CANCELLED and reservation.cancel_reason == "expired":
        intro = "intro_expired"
    parts = [
        text["hello"].format(name=reservation.guest.full_name),
        text[intro].format(hotel=hotel.name),
        stays,
    ]
    if kind != Status.CANCELLED:
        parts.append(text["total"].format(amount=_money(total, reservation.currency, language)))
    if kind == Status.AWAITING_PAYMENT and reservation.payment_method == "bank_transfer":
        deposit = sum(
            (Decimal(p.data["deposit"]["amount"]) for p in prices if p.data["deposit"]),
            Decimal(0),
        )
        due = reservation.payment_due_at.astimezone(ZoneInfo(hotel.timezone or "UTC"))
        parts.append(
            text["transfer"].format(
                amount=_money(deposit or total, reservation.currency, language),
                due=_day(due, language),
                reference=reservation.reference,
            )
            + "\n"
            + website.content_for(hotel).bank_details
        )
    if kind == Status.AWAITING_PAYMENT and reservation.payment_method not in (
        "",
        "bank_transfer",
    ):
        due = reservation.payment_due_at.astimezone(ZoneInfo(hotel.timezone or "UTC"))
        parts.append(text["pay_online"].format(due=f"{_day(due, language)} {due:%H:%M}"))
    if kind == Status.CONFIRMED and reservation.payment_method == "at_hotel":
        parts.append(text["at_hotel"])
    if penalty := Decimal(payload.get("penalty", "0")):
        parts.append(text["penalty"].format(amount=_money(penalty, reservation.currency, language)))
    action = "view" if kind == Status.CANCELLED else "manage"
    parts.append(text[action].format(link=_link(locale, links.booking_token(reservation))))
    subject = text[kind].format(reference=reservation.reference)
    _send(hotel, reservation.guest.email, subject, parts)


@outbox.handler("payment.email")
def send_payment_email(payload: dict) -> None:
    payment = Payment.objects.select_related(
        "folio__reservation__guest", "folio__reservation__hotel"
    ).get(id=payload["payment_id"])
    reservation = payment.folio.reservation
    if not reservation.guest.email:
        return
    kind = payload["kind"]
    # Paid in the meantime by another attempt: do not report a failure.
    if kind == "failed" and reservation.status != Status.AWAITING_PAYMENT:
        return
    language = _language(reservation.locale)
    text = TEXT[language]
    values = {
        "reference": reservation.reference,
        "amount": _money(payment.amount, payment.currency, language),
    }
    parts = [
        text["hello"].format(name=reservation.guest.full_name),
        text[f"{kind}_body"].format(**values),
    ]
    if kind == "received":
        parts.append(text["not_fiscal"])
    token = links.booking_token(reservation)
    parts.append(text["view"].format(link=_link(reservation.locale, token)))
    _send(
        reservation.hotel,
        reservation.guest.email,
        text[f"{kind}_subject"].format(**values),
        parts,
    )


@outbox.handler("reservation.access_link")
def send_access_link(payload: dict) -> None:
    hotel = Hotel.objects.get(id=payload["hotel_id"])
    email, locale = payload["email"], payload["locale"]
    if not Reservation.objects.filter(hotel=hotel, guest__email__iexact=email).exists():
        return
    text = TEXT[_language(locale)]
    link = _link(locale, links.email_token(hotel.id, email))
    _send(
        hotel,
        email,
        text["link_subject"].format(hotel=hotel.name),
        [text["link_body"].format(link=link)],
    )
