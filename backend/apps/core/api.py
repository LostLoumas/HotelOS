"""Serializer building blocks shared by hotel-scoped resources."""

from rest_framework import serializers


class HotelModelSerializer(serializers.ModelSerializer):
    """Relations can only point at records of the signed-in user's hotel."""

    def get_fields(self):
        fields = super().get_fields()
        request = self.context.get("request")
        hotel_id = getattr(getattr(request, "user", None), "hotel_id", None)
        for field in fields.values():
            relation = getattr(field, "child_relation", field)
            queryset = getattr(relation, "queryset", None)
            if queryset is not None and any(f.name == "hotel" for f in queryset.model._meta.fields):
                relation.queryset = queryset.filter(hotel_id=hotel_id)
        return fields
