from drf_spectacular.types import OpenApiTypes
from drf_spectacular.utils import extend_schema_field
from rest_framework import serializers

from .countries import LOCALES


@extend_schema_field(OpenApiTypes.OBJECT)
class I18nField(serializers.DictField):
    """Translated text keyed by locale. At least one translation unless optional."""

    child = serializers.CharField(max_length=4000, allow_blank=True)

    def to_internal_value(self, data):
        value = super().to_internal_value(data)
        if unknown := set(value) - set(LOCALES):
            raise serializers.ValidationError(f"unknown_locale: {', '.join(sorted(unknown))}")
        value = {locale: text.strip() for locale, text in value.items() if text.strip()}
        if self.required and not value:
            raise serializers.ValidationError("required")
        return value


@extend_schema_field(OpenApiTypes.OBJECT)
class LongI18nField(I18nField):
    """For whole documents, such as the privacy notice."""

    child = serializers.CharField(max_length=40_000, allow_blank=True)
