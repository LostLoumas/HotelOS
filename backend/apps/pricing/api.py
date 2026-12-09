from rest_framework import serializers

from apps.audit import crud
from apps.core.api import HotelModelSerializer
from apps.localization.fields import I18nField

from .models import (
    CancellationPolicy,
    DepositPolicy,
    LengthDiscount,
    OccupancyFee,
    Promotion,
    RatePlan,
    RateRule,
)


class TierSerializer(serializers.Serializer):
    days_before = serializers.IntegerField(min_value=1, max_value=730)
    penalty_type = serializers.ChoiceField(choices=["percent", "nights", "fixed"])
    value = serializers.DecimalField(max_digits=14, decimal_places=2, min_value=0)


class CancellationPolicySerializer(HotelModelSerializer):
    name = I18nField()
    tiers = TierSerializer(many=True, required=False)

    class Meta:
        model = CancellationPolicy
        fields = ["id", "name", "tiers", "no_show_percent"]
        extra_kwargs = {"no_show_percent": {"min_value": 0, "max_value": 100}}

    def validate_tiers(self, tiers):
        return [{**tier, "value": str(tier["value"])} for tier in tiers]


class DepositPolicySerializer(HotelModelSerializer):
    name = I18nField()

    class Meta:
        model = DepositPolicy
        fields = ["id", "name", "type", "value", "due_days_before"]
        extra_kwargs = {"value": {"min_value": 0}}


class RatePlanSerializer(HotelModelSerializer):
    name = I18nField()

    class Meta:
        model = RatePlan
        fields = [
            "id",
            "code",
            "name",
            "currency",
            "cancellation_policy",
            "deposit_policy",
            "min_stay",
            "max_stay",
            "is_public",
            "is_active",
        ]

    def validate_currency(self, value):
        if self.instance and self.instance.currency != value and self.instance.rules.exists():
            raise serializers.ValidationError("currency_locked")
        return value


class RateRuleSerializer(HotelModelSerializer):
    weekdays = serializers.ListField(
        child=serializers.IntegerField(min_value=1, max_value=7), required=False
    )

    class Meta:
        model = RateRule
        fields = [
            "id",
            "rate_plan",
            "category",
            "kind",
            "start_date",
            "end_date",
            "weekdays",
            "nightly_price",
            "priority",
            "closed_to_arrival",
        ]
        extra_kwargs = {"nightly_price": {"min_value": 0}}

    def validate(self, data):
        def value(name, default=None):
            return data.get(name, getattr(self.instance, name, default))

        start, end = value("start_date"), value("end_date")
        if start and end and end < start:
            raise serializers.ValidationError({"end_date": "before_start"})
        days = set(value("weekdays", []) or range(1, 8))
        others = RateRule.objects.filter(
            rate_plan=value("rate_plan"),
            category=value("category"),
            priority=value("priority", 0),
        ).exclude(pk=getattr(self.instance, "pk", None))
        for other in others:
            dates_overlap = (not end or not other.start_date or other.start_date <= end) and (
                not start or not other.end_date or start <= other.end_date
            )
            if dates_overlap and days & set(other.weekdays or range(1, 8)):
                # Two prices for one night would make the result arbitrary.
                raise serializers.ValidationError({"priority": "ambiguous_rule"})
        return data


class OccupancyFeeSerializer(HotelModelSerializer):
    class Meta:
        model = OccupancyFee
        fields = ["id", "rate_plan", "guest_type", "age_from", "age_to", "amount"]
        extra_kwargs = {"amount": {"min_value": 0}}

    def validate(self, data):
        def value(name, default=None):
            return data.get(name, getattr(self.instance, name, default))

        low, high = value("age_from", 0), value("age_to", 17)
        if high < low:
            raise serializers.ValidationError({"age_to": "before_start"})
        others = OccupancyFee.objects.filter(
            rate_plan=value("rate_plan"), guest_type=value("guest_type")
        ).exclude(pk=getattr(self.instance, "pk", None))
        if value("guest_type") == "adult" and others.exists():
            raise serializers.ValidationError({"guest_type": "ambiguous_rule"})
        if any(o.age_from <= high and low <= o.age_to for o in others):
            raise serializers.ValidationError({"age_from": "ambiguous_rule"})
        return data


class LengthDiscountSerializer(HotelModelSerializer):
    class Meta:
        model = LengthDiscount
        fields = ["id", "rate_plan", "min_nights", "percent"]
        extra_kwargs = {"min_nights": {"min_value": 2}}


class PromotionSerializer(HotelModelSerializer):
    class Meta:
        model = Promotion
        fields = [
            "id",
            "code",
            "discount_type",
            "value",
            "currency",
            "book_from",
            "book_to",
            "stay_from",
            "stay_to",
            "min_nights",
            "usage_limit",
            "used_count",
            "is_active",
        ]
        read_only_fields = ["used_count"]

    def validate(self, data):
        def value(name):
            return data.get(name, getattr(self.instance, name, None))

        if value("discount_type") == "percent" and value("value") > 100:
            raise serializers.ValidationError({"value": "above_100"})
        if value("discount_type") == "fixed" and not value("currency"):
            raise serializers.ValidationError({"currency": "required"})
        return data


LIST = {"GET": "rates.view", "POST": "rates.manage"}
DETAIL = {"GET": "rates.view", "PATCH": "rates.manage", "DELETE": "rates.manage"}
EDIT = {"GET": "rates.view", "PATCH": "rates.manage"}


def _views(model, serializer, *, deletable=True):
    base = crud.HotelDetail if deletable else crud.HotelEditable
    attrs = {"queryset": model.objects.all(), "serializer_class": serializer}
    return (
        type(f"{model.__name__}List", (crud.HotelList,), {**attrs, "required_permissions": LIST}),
        type(
            f"{model.__name__}Detail",
            (base,),
            {**attrs, "required_permissions": DETAIL if deletable else EDIT},
        ),
    )


RESOURCES = {
    "cancellation-policies": _views(CancellationPolicy, CancellationPolicySerializer),
    "deposit-policies": _views(DepositPolicy, DepositPolicySerializer),
    "rate-plans": _views(RatePlan, RatePlanSerializer, deletable=False),
    "rate-rules": _views(RateRule, RateRuleSerializer),
    "occupancy-fees": _views(OccupancyFee, OccupancyFeeSerializer),
    "length-discounts": _views(LengthDiscount, LengthDiscountSerializer),
    "promotions": _views(Promotion, PromotionSerializer, deletable=False),
}
