"""Hotel-scoped CRUD views whose changes are audited."""

from django.db import transaction
from rest_framework import generics

from . import services as audit


class _Scoped:
    def get_queryset(self):
        if getattr(self, "swagger_fake_view", False):
            return self.queryset.none()
        return self.queryset.filter(hotel_id=self.request.user.hotel_id)

    def _audit(self, action, obj, data=None):
        name = obj._meta.model_name
        audit.record(
            f"{name}.{action}",
            actor=self.request.user,
            hotel_id=self.request.user.hotel_id,
            obj=obj,
            changes={key: str(value) for key, value in (data or {}).items()},
        )


class HotelList(_Scoped, generics.ListCreateAPIView):
    pagination_class = None  # configuration lists are small and needed whole by forms

    @transaction.atomic
    def perform_create(self, serializer):
        obj = serializer.save(hotel_id=self.request.user.hotel_id)
        self._audit("created", obj, serializer.validated_data)


class HotelDetail(_Scoped, generics.RetrieveUpdateDestroyAPIView):
    http_method_names = ["get", "patch", "delete", "options"]

    @transaction.atomic
    def perform_update(self, serializer):
        obj = serializer.save()
        self._audit("updated", obj, serializer.validated_data)

    @transaction.atomic
    def perform_destroy(self, instance):
        self._audit("deleted", instance)
        instance.delete()


class HotelEditable(HotelDetail):
    """For records that are deactivated rather than deleted."""

    http_method_names = ["get", "patch", "options"]
