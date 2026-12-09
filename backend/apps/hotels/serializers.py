import zoneinfo

from rest_framework import serializers

from apps.core.money import CURRENCY_CHOICES
from apps.localization.countries import COUNTRY_CHOICES, LOCALE_CHOICES

from .models import ExchangeRate, Hotel, HotelSettings


class AddressSerializer(serializers.Serializer):
    line1 = serializers.CharField(max_length=200, required=False, allow_blank=True)
    line2 = serializers.CharField(max_length=200, required=False, allow_blank=True)
    postal_code = serializers.CharField(max_length=20, required=False, allow_blank=True)
    city = serializers.CharField(max_length=100, required=False, allow_blank=True)


def validate_timezone(value):
    if value and value not in zoneinfo.available_timezones():
        raise serializers.ValidationError("unknown_timezone")


class HotelSerializer(serializers.ModelSerializer):
    address = AddressSerializer(required=False)
    timezone = serializers.CharField(max_length=64, required=False, validators=[validate_timezone])
    country_code = serializers.ChoiceField(choices=COUNTRY_CHOICES, required=False)
    default_currency = serializers.ChoiceField(choices=CURRENCY_CHOICES, required=False)
    default_locale = serializers.ChoiceField(choices=LOCALE_CHOICES, required=False)

    class Meta:
        model = Hotel
        fields = [
            "id",
            "name",
            "legal_name",
            "country_code",
            "nif",
            "address",
            "municipality",
            "phone",
            "email",
            "timezone",
            "default_currency",
            "default_locale",
            "status",
        ]
        read_only_fields = ["id", "status"]


class SetupSerializer(HotelSerializer):
    country_code = serializers.ChoiceField(choices=COUNTRY_CHOICES)
    name = serializers.CharField(max_length=200)

    class Meta(HotelSerializer.Meta):
        fields = [f for f in HotelSerializer.Meta.fields if f not in ("id", "status")]
        read_only_fields = []


class SetupStatusSerializer(serializers.Serializer):
    configured = serializers.BooleanField()


class HotelSettingsSerializer(serializers.ModelSerializer):
    enabled_locales = serializers.ListField(
        child=serializers.ChoiceField(choices=LOCALE_CHOICES), allow_empty=False, required=False
    )
    hold_minutes = serializers.IntegerField(min_value=1, max_value=1440, required=False)

    class Meta:
        model = HotelSettings
        exclude = ["id", "hotel", "created_at", "updated_at"]


class PublicHotelSerializer(serializers.ModelSerializer):
    address = AddressSerializer()
    enabled_locales = serializers.ListField(
        child=serializers.CharField(), source="settings.enabled_locales"
    )

    class Meta:
        model = Hotel
        fields = [
            "name",
            "country_code",
            "address",
            "phone",
            "email",
            "timezone",
            "default_currency",
            "default_locale",
            "enabled_locales",
        ]


class LocalesSerializer(serializers.Serializer):
    default = serializers.CharField()
    enabled = serializers.ListField(child=serializers.CharField())


class ExchangeRateSerializer(serializers.ModelSerializer):
    class Meta:
        model = ExchangeRate
        fields = ["id", "base", "quote", "rate", "effective_at", "source", "created_at"]
        read_only_fields = ["id", "created_at"]

    def validate(self, data):
        if data["base"] == data["quote"]:
            raise serializers.ValidationError({"quote": "same_currency"})
        if data["rate"] <= 0:
            raise serializers.ValidationError({"rate": "must_be_positive"})
        return data
