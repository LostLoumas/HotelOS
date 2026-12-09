"""The public booking endpoints. No account: access to a booking is by signed link."""

import hashlib
from datetime import timedelta
from decimal import Decimal

from django.core.cache import cache
from django.db import transaction
from django.shortcuts import get_object_or_404
from drf_spectacular.utils import OpenApiParameter, extend_schema, extend_schema_field
from rest_framework import serializers
from rest_framework.response import Response
from rest_framework.throttling import ScopedRateThrottle

from apps.availability import services as availability
from apps.availability.models import RoomAllocation
from apps.core import idempotency, outbox
from apps.core.errors import DomainError
from apps.core.views import PublicAPIView
from apps.hotels.api import public_hotel
from apps.localization.countries import LOCALE_CHOICES
from apps.payments import services as ledger
from apps.payments.models import ONLINE_METHODS, OPEN, Payment
from apps.payments.providers import ProviderError
from apps.pricing import engine
from apps.pricing.models import RatePlan, RateRule
from apps.rooms.api import AmenitySerializer, PhotoSerializer
from apps.rooms.models import Room, RoomCategory
from apps.services.models import Service
from apps.website import services as website

from . import billing, links, online, services
from .models import Reservation, Status
from .serializers import SearchSerializer, ServiceSelectionSerializer

LINKS_PER_EMAIL_PER_HOUR = 3
LEFT_SHOWN = online.MAX_ROOMS
TOKEN_HEADER = OpenApiParameter("X-Booking-Token", str, "header", required=True)


def _valid(serializer_class, data, **kwargs):
    serializer = serializer_class(data=data, **kwargs)
    serializer.is_valid(raise_exception=True)
    return serializer.validated_data


class _Throttled(PublicAPIView):
    throttle_classes = [ScopedRateThrottle]


# ---- room types and extras ------------------------------------------------------------------


class MoneySerializer(serializers.Serializer):
    amount = serializers.CharField()
    currency = serializers.CharField()


class TermsSerializer(serializers.Serializer):
    name = serializers.JSONField()
    cancellation_tiers = serializers.JSONField()
    deposit_type = serializers.CharField(allow_null=True)
    deposit_value = serializers.CharField(allow_null=True)


class PublicCategorySerializer(serializers.ModelSerializer):
    name = serializers.JSONField()
    description = serializers.JSONField()
    beds = serializers.ListField(child=serializers.CharField())
    photos = PhotoSerializer(many=True)
    amenities = AmenitySerializer(many=True)
    from_price = serializers.SerializerMethodField()

    class Meta:
        model = RoomCategory
        fields = [
            "id",
            "slug",
            "name",
            "description",
            "max_adults",
            "max_children",
            "max_occupancy",
            "size_m2",
            "beds",
            "photos",
            "amenities",
            "from_price",
        ]

    @extend_schema_field(MoneySerializer(allow_null=True))
    def get_from_price(self, category) -> dict | None:
        hotel = self.context["hotel"]
        if hotel.status != "live":
            return None
        lowest = (
            RateRule.objects.filter(
                category=category, rate_plan__is_active=True, rate_plan__is_public=True
            )
            .exclude(end_date__lt=availability.business_date(hotel))
            .select_related("rate_plan")
            .order_by("nightly_price")
        )
        rule = lowest.filter(rate_plan__currency=hotel.default_currency).first() or lowest.first()
        if not rule:
            return None
        return {"amount": f"{rule.nightly_price:.2f}", "currency": rule.rate_plan.currency}


class PublicCategoryDetailSerializer(PublicCategorySerializer):
    rate_terms = serializers.SerializerMethodField()

    class Meta(PublicCategorySerializer.Meta):
        fields = [*PublicCategorySerializer.Meta.fields, "rate_terms"]

    @extend_schema_field(TermsSerializer(many=True))
    def get_rate_terms(self, category) -> list:
        plans = (
            RatePlan.objects.filter(is_active=True, is_public=True, rules__category=category)
            .select_related("cancellation_policy", "deposit_policy")
            .distinct()
        )
        return [
            {
                "name": plan.name,
                "cancellation_tiers": plan.cancellation_policy.tiers,
                "deposit_type": plan.deposit_policy and plan.deposit_policy.type,
                "deposit_value": plan.deposit_policy and str(plan.deposit_policy.value),
            }
            for plan in plans
        ]


def _published(hotel):
    return RoomCategory.objects.filter(hotel=hotel, is_published=True).prefetch_related(
        "photos", "amenities"
    )


class CategoryList(PublicAPIView):
    @extend_schema(
        operation_id="public_room_categories_list",
        responses=PublicCategorySerializer(many=True),
    )
    def get(self, request):
        hotel = public_hotel()
        return Response(
            PublicCategorySerializer(_published(hotel), many=True, context={"hotel": hotel}).data
        )


class CategoryDetail(PublicAPIView):
    @extend_schema(responses=PublicCategoryDetailSerializer)
    def get(self, request, slug):
        hotel = public_hotel()
        category = get_object_or_404(_published(hotel), slug=slug)
        return Response(PublicCategoryDetailSerializer(category, context={"hotel": hotel}).data)


class DaySerializer(serializers.Serializer):
    date = serializers.DateField()
    available = serializers.BooleanField()
    price = serializers.CharField(allow_null=True)
    currency = serializers.CharField(allow_null=True)


class CategoryCalendar(_Throttled):
    """Night by night. Advisory: a search for the exact dates decides."""

    throttle_scope = "search"

    @extend_schema(
        parameters=[OpenApiParameter("start", str), OpenApiParameter("days", int)],
        responses=DaySerializer(many=True),
    )
    def get(self, request, slug):
        hotel = public_hotel()
        online.require_open(hotel)
        category = get_object_or_404(_published(hotel), slug=slug)
        today = availability.business_date(hotel)
        try:
            start = serializers.DateField().to_internal_value(
                request.query_params.get("start") or today.isoformat()
            )
            days = min(max(int(request.query_params.get("days", 31)), 1), 62)
        except (ValueError, serializers.ValidationError):
            raise DomainError("invalid_dates", "Check the dates.") from None
        start = max(start, today)
        if start > today + services.MAX_ADVANCE:
            raise DomainError("invalid_dates", "Check the dates.")
        rooms = Room.objects.filter(category=category, service_state=Room.ServiceState.IN_SERVICE)
        total = rooms.count()
        taken = [
            a.stay
            for a in availability.live(RoomAllocation.objects.filter(room__in=rooms)).filter(
                stay__overlap=availability.stay_range(start, start + timedelta(days=days))
            )
        ]
        plans = RatePlan.objects.filter(hotel=hotel, is_active=True, is_public=True)
        rules = [(plan.currency, list(plan.rules.filter(category=category))) for plan in plans]
        result = []
        for offset in range(days):
            day = start + timedelta(days=offset)
            prices = [
                (price, currency)
                for currency, plan_rules in rules
                if (price := engine.nightly_price(plan_rules, day)) is not None
            ]
            price, currency = min(prices, default=(None, None))
            busy = sum(1 for s in taken if s.lower <= day < s.upper)
            result.append(
                {
                    "date": day,
                    "available": price is not None and busy < total,
                    "price": None if price is None else f"{price:.2f}",
                    "currency": currency,
                }
            )
        return Response(DaySerializer(result, many=True).data)


class PublicServiceSerializer(serializers.ModelSerializer):
    name = serializers.JSONField()

    class Meta:
        model = Service
        fields = ["id", "kind", "name", "price", "currency", "price_basis"]


class ServiceList(PublicAPIView):
    @extend_schema(responses=PublicServiceSerializer(many=True))
    def get(self, request):
        items = Service.objects.filter(hotel=public_hotel(), bookable_online=True, is_active=True)
        return Response(PublicServiceSerializer(items, many=True).data)


# ---- search, quote, hold, book --------------------------------------------------------------


class PublicOfferSerializer(serializers.Serializer):
    rate_plan = serializers.UUIDField()
    name = serializers.JSONField()
    currency = serializers.CharField()
    total = serializers.CharField()
    deposit = serializers.CharField()
    cancellation_tiers = serializers.JSONField()


class PublicAvailabilitySerializer(serializers.Serializer):
    category = serializers.UUIDField()
    slug = serializers.CharField()
    name = serializers.JSONField()
    photo = serializers.CharField(allow_null=True)
    left = serializers.IntegerField()
    unavailable_code = serializers.CharField(allow_null=True)
    offers = PublicOfferSerializer(many=True)


class Availability(_Throttled):
    throttle_scope = "search"

    @extend_schema(parameters=[SearchSerializer], responses=PublicAvailabilitySerializer(many=True))
    def get(self, request):
        hotel = public_hotel()
        online.require_open(hotel)
        query = _valid(SearchSerializer, request.query_params)
        check_in, check_out = query["check_in"], query["check_out"]
        online.check_dates(hotel, check_in, check_out)
        today = availability.business_date(hotel)
        plans = list(
            RatePlan.objects.filter(hotel=hotel, is_active=True, is_public=True).select_related(
                "cancellation_policy", "deposit_policy"
            )
        )
        results = []
        for category in _published(hotel):
            offers, reasons = [], []
            for plan in plans:
                if not plan.rules.filter(category=category).exists():
                    continue
                stay = engine.StayRequest(
                    category=category,
                    rate_plan=plan,
                    check_in=check_in,
                    check_out=check_out,
                    adults=query["adults"],
                    children_ages=tuple(query["children_ages"]),
                )
                try:
                    price = engine.price(hotel, stay, today)
                except DomainError as error:
                    reasons.append(error.code)
                    continue
                offers.append(
                    {
                        "rate_plan": plan.id,
                        "name": plan.name,
                        "currency": plan.currency,
                        "total": price["total"],
                        "deposit": price["deposit"]["amount"] if price["deposit"] else "0.00",
                        "cancellation_tiers": price["cancellation"]["tiers"],
                    }
                )
            left = availability.free_count(category, hotel, check_in, check_out)
            photo = next(iter(category.photos.all()), None)
            reason = None
            if not offers:
                reason = reasons[0] if reasons else "rate_unavailable"
            elif not left:
                reason = "no_availability"
            results.append(
                {
                    "category": category.id,
                    "slug": category.slug,
                    "name": category.name,
                    "photo": photo.image.url if photo else None,
                    "left": min(left, LEFT_SHOWN),
                    "unavailable_code": reason,
                    "offers": sorted(offers, key=lambda o: Decimal(o["total"])),
                }
            )
        return Response(PublicAvailabilitySerializer(results, many=True).data)


class PublicRoomSerializer(serializers.Serializer):
    category = serializers.UUIDField()
    rate_plan = serializers.UUIDField()
    check_in = serializers.DateField()
    check_out = serializers.DateField()
    adults = serializers.IntegerField(min_value=1, max_value=20)
    children_ages = serializers.ListField(
        child=serializers.IntegerField(min_value=0, max_value=17), required=False, max_length=10
    )
    services = ServiceSelectionSerializer(many=True, required=False, max_length=20)


class PublicQuoteRequestSerializer(serializers.Serializer):
    rooms = PublicRoomSerializer(many=True, allow_empty=False, max_length=online.MAX_ROOMS)
    promo_code = serializers.CharField(max_length=30, required=False, allow_blank=True)


class PublicQuoteSerializer(serializers.Serializer):
    id = serializers.UUIDField()
    currency = serializers.CharField()
    total = serializers.CharField()
    deposit = serializers.CharField()
    expires_at = serializers.DateTimeField()
    payment_methods = serializers.ListField(child=serializers.CharField())
    rooms = serializers.JSONField()


def _quoted_rooms(quote) -> list[dict]:
    """The stored request, checked again as if the browser had just sent it."""
    stored = quote.request["rooms"]
    if any(room.get("tourist_exempt") for room in stored):
        raise DomainError("quote_expired", "Check the price again.", status=409)
    return _valid(PublicRoomSerializer, stored, many=True)


class Quotes(_Throttled):
    throttle_scope = "search"

    @extend_schema(request=PublicQuoteRequestSerializer, responses={201: PublicQuoteSerializer})
    def post(self, request):
        hotel = public_hotel()
        data = _valid(PublicQuoteRequestSerializer, request.data)
        quote = online.create_quote(hotel, data["rooms"], data.get("promo_code", ""))
        result = quote.result
        return Response(
            PublicQuoteSerializer(
                {
                    "id": quote.id,
                    "currency": quote.currency,
                    "total": result["total"],
                    "deposit": result["deposit"],
                    "expires_at": quote.expires_at,
                    "payment_methods": online.payment_methods(
                        hotel, data["rooms"], result["deposit"], quote.currency
                    ),
                    "rooms": result["rooms"],
                }
            ).data,
            status=201,
        )


class HoldRequestSerializer(serializers.Serializer):
    quote = serializers.UUIDField()


class HoldSerializer(serializers.Serializer):
    token = serializers.CharField()
    expires_at = serializers.DateTimeField()


class Holds(_Throttled):
    # Tighter than the rest: a hold takes rooms off sale without asking who the visitor is.
    throttle_scope = "holds"

    @extend_schema(request=HoldRequestSerializer, responses={201: HoldSerializer})
    def post(self, request):
        hotel = public_hotel()
        quote = online.live_quote(hotel, _valid(HoldRequestSerializer, request.data)["quote"])
        hold, token = online.create_hold(hotel, _quoted_rooms(quote))
        return Response(
            HoldSerializer({"token": token, "expires_at": hold.expires_at}).data, status=201
        )


class HoldDetail(_Throttled):
    throttle_scope = "booking"

    @extend_schema(responses={204: None})
    def delete(self, request, token):
        online.release_hold(public_hotel(), token)
        return Response(status=204)


class BookingGuestSerializer(serializers.Serializer):
    full_name = serializers.CharField(max_length=200)
    email = serializers.EmailField()
    phone = serializers.CharField(max_length=30)
    nationality = serializers.CharField(max_length=2, required=False, allow_blank=True)
    residence_country = serializers.CharField(max_length=2, required=False, allow_blank=True)
    nif = serializers.CharField(max_length=20, required=False, allow_blank=True)


class BookingRequestSerializer(serializers.Serializer):
    hold = serializers.CharField(max_length=64)
    quote = serializers.UUIDField()
    guest = BookingGuestSerializer()
    payment_method = serializers.ChoiceField(choices=["at_hotel", "bank_transfer", *ONLINE_METHODS])
    locale = serializers.ChoiceField(choices=LOCALE_CHOICES)
    special_requests = serializers.CharField(max_length=2000, required=False, allow_blank=True)
    accept_terms = serializers.BooleanField()

    def validate_accept_terms(self, value):
        if not value:
            raise serializers.ValidationError("required")
        return value


# ---- a guest's bookings ---------------------------------------------------------------------


class PublicStaySerializer(serializers.Serializer):
    category_name = serializers.JSONField()
    check_in = serializers.DateField()
    check_out = serializers.DateField()
    adults = serializers.IntegerField()
    children_ages = serializers.ListField(child=serializers.IntegerField())
    price = serializers.JSONField()


class PublicPaymentSerializer(serializers.Serializer):
    id = serializers.UUIDField()
    status = serializers.CharField()
    method = serializers.CharField()
    amount = serializers.CharField()
    currency = serializers.CharField()
    instructions = serializers.JSONField()


class PublicBookingSerializer(serializers.Serializer):
    reference = serializers.CharField()
    status = serializers.CharField()
    guest_name = serializers.CharField()
    email = serializers.CharField()
    currency = serializers.CharField()
    total = serializers.CharField()
    deposit = serializers.CharField()
    payment_method = serializers.CharField(allow_blank=True)
    payment_due_at = serializers.DateTimeField(allow_null=True)
    bank_details = serializers.CharField(allow_blank=True)
    cancellable = serializers.BooleanField()
    cancellation_penalty = serializers.CharField()
    paid = serializers.CharField()
    refunded = serializers.CharField()
    due_now = serializers.CharField()
    pay_methods = serializers.ListField(child=serializers.CharField())
    payment = serializers.SerializerMethodField(allow_null=True)
    rooms = PublicStaySerializer(many=True)

    @extend_schema_field(PublicPaymentSerializer(allow_null=True))
    def get_payment(self, booking):
        latest = booking["payment"]
        return PublicPaymentSerializer(latest).data if latest else None


class CreatedBookingSerializer(PublicBookingSerializer):
    token = serializers.CharField()


def _booking(reservation: Reservation) -> dict:
    lines = list(reservation.rooms.select_related("category").prefetch_related("snapshots"))
    prices = [list(line.snapshots.all())[-1].data for line in lines]
    total = sum((Decimal(p["total"]) for p in prices), Decimal("0.00"))
    deposit = sum(
        (Decimal(p["deposit"]["amount"]) for p in prices if p["deposit"]), Decimal("0.00")
    )
    awaiting = (
        reservation.status == Status.AWAITING_PAYMENT
        and reservation.payment_method == "bank_transfer"
    )
    folio = reservation.folios.filter(currency=reservation.currency).first()
    paid = refunded = Decimal("0.00")
    latest = None
    if folio:
        paid, refunded = ledger.received(folio), ledger.refunded(folio)
        latest = folio.payments.first()
        due = billing.due_now(reservation, folio)
    else:
        wanted = {
            Status.AWAITING_PAYMENT: deposit or total,
            Status.CONFIRMED: total,
            Status.CHECKED_IN: total,
        }
        due = wanted.get(reservation.status, Decimal("0.00"))
    pay_methods = []
    if due > 0:
        pay_methods = sorted(ledger.online_methods(reservation.hotel, reservation.currency))
        first = min(line.check_in for line in lines)
        if (first - availability.business_date(reservation.hotel)).days <= billing.VOUCHER_DAYS:
            pay_methods = [m for m in pay_methods if m != "multibanco"]
    return {
        "paid": f"{paid:.2f}",
        "refunded": f"{refunded:.2f}",
        "due_now": f"{due:.2f}",
        "pay_methods": pay_methods,
        "payment": latest,
        "reference": reservation.reference,
        "status": reservation.status,
        "guest_name": reservation.guest.full_name,
        "email": reservation.guest.email,
        "currency": reservation.currency,
        "total": f"{total:.2f}",
        "deposit": f"{deposit:.2f}",
        "payment_method": reservation.payment_method,
        "payment_due_at": reservation.payment_due_at,
        "bank_details": (website.content_for(reservation.hotel).bank_details if awaiting else ""),
        "cancellable": online.cancellable(reservation),
        "cancellation_penalty": f"{services.penalty_for(reservation):.2f}",
        "rooms": [
            {
                "category_name": line.category.name,
                "check_in": line.check_in,
                "check_out": line.check_out,
                "adults": line.adults,
                "children_ages": line.children_ages,
                "price": price,
            }
            for line, price in zip(lines, prices, strict=True)
        ],
    }


def _mine(request):
    hotel = public_hotel()
    return links.reservations_for(hotel, request.headers.get("X-Booking-Token", ""))


def _one(request, reference) -> Reservation:
    return get_object_or_404(_mine(request), reference=reference)


class Bookings(_Throttled):
    throttle_scope = "booking"

    @extend_schema(
        operation_id="public_bookings_list",
        parameters=[TOKEN_HEADER],
        responses=PublicBookingSerializer(many=True),
    )
    def get(self, request):
        return Response(
            PublicBookingSerializer([_booking(r) for r in _mine(request)[:20]], many=True).data
        )

    @extend_schema(
        request=BookingRequestSerializer,
        responses={201: CreatedBookingSerializer},
        parameters=[OpenApiParameter("Idempotency-Key", str, "header", required=True)],
    )
    def post(self, request):
        hotel = public_hotel()
        data = _valid(BookingRequestSerializer, request.data)

        def make() -> dict:
            quote = online.live_quote(hotel, data["quote"])
            reservation = online.book(hotel, data["hold"], quote, _quoted_rooms(quote), data)
            return {"id": str(reservation.id)}

        result = idempotency.run_once(
            f"public-booking:{hotel.id}",
            request.headers.get("Idempotency-Key", ""),
            request.data,
            make,
        )
        reservation = Reservation.objects.select_related("guest", "hotel").get(pk=result["id"])
        body = {**_booking(reservation), "token": links.booking_token(reservation)}
        return Response(CreatedBookingSerializer(body).data, status=201)


class BookingDetail(_Throttled):
    throttle_scope = "booking"

    @extend_schema(parameters=[TOKEN_HEADER], responses=PublicBookingSerializer)
    def get(self, request, reference):
        return Response(PublicBookingSerializer(_booking(_one(request, reference))).data)


class CancelRequestSerializer(serializers.Serializer):
    expected_penalty = serializers.DecimalField(max_digits=14, decimal_places=2)


class BookingCancel(_Throttled):
    throttle_scope = "booking"

    @extend_schema(
        parameters=[TOKEN_HEADER],
        request=CancelRequestSerializer,
        responses=PublicBookingSerializer,
    )
    def post(self, request, reference):
        data = _valid(CancelRequestSerializer, request.data)
        reservation = online.cancel(_one(request, reference), data["expected_penalty"])
        return Response(PublicBookingSerializer(_booking(reservation)).data)


class PayRequestSerializer(serializers.Serializer):
    method = serializers.ChoiceField(choices=ONLINE_METHODS)
    locale = serializers.ChoiceField(choices=LOCALE_CHOICES)


class BookingPayments(_Throttled):
    throttle_scope = "booking"

    @extend_schema(
        parameters=[
            TOKEN_HEADER,
            OpenApiParameter("Idempotency-Key", str, "header", required=True),
        ],
        request=PayRequestSerializer,
        responses={201: PublicPaymentSerializer},
    )
    def post(self, request, reference):
        data = _valid(PayRequestSerializer, request.data)
        payment = billing.pay_online(
            _one(request, reference),
            data["method"],
            request.headers.get("Idempotency-Key", ""),
            data["locale"],
        )
        return Response(PublicPaymentSerializer(payment).data, status=201)


class PaymentStatus(_Throttled):
    """Polled by the return page while a payment is on its way."""

    throttle_scope = "search"

    @extend_schema(parameters=[TOKEN_HEADER], responses=PublicPaymentSerializer)
    def get(self, request, pk):
        payment = get_object_or_404(
            Payment.objects.select_related("provider_account__hotel"),
            pk=pk,
            folio__reservation__in=_mine(request).values("id"),
        )
        # Ask the provider too, at most every few seconds: callbacks can be late.
        if payment.status in OPEN and cache.add(f"payment-poll:{payment.id}", 1, 5):
            try:
                payment = ledger.refresh(payment)
            except ProviderError:
                pass
        return Response(PublicPaymentSerializer(payment).data)


class LinkRequestSerializer(serializers.Serializer):
    email = serializers.EmailField()
    locale = serializers.ChoiceField(choices=LOCALE_CHOICES)


class BookingLinks(_Throttled):
    throttle_scope = "links"

    @extend_schema(request=LinkRequestSerializer, responses={202: None})
    @transaction.atomic
    def post(self, request):
        """Always answers the same, so it cannot be used to learn who has a booking."""
        hotel = public_hotel()
        data = _valid(LinkRequestSerializer, request.data)
        email = data["email"].lower()
        key = "booking-link:" + hashlib.sha256(email.encode()).hexdigest()
        cache.add(key, 0, 60 * 60)
        if cache.incr(key) <= LINKS_PER_EMAIL_PER_HOUR:
            outbox.publish(
                "reservation.access_link",
                {"hotel_id": str(hotel.id), "email": email, "locale": data["locale"]},
            )
        return Response(status=202)
