"""Hotel-scoped CRUD views whose changes are audited."""

from django.db import transaction
from rest_framework import generics

from . import services as audit


class _Scoped:
    # Off for records about people: the log cannot be edited or erased, so it keeps
    # which fields were filled in or changed, never what was typed.
    audit_values = True

    def get_queryset(self):
        if getattr(self, "swagger_fake_view", False):
            return self.queryset.none()
        return self.queryset.filter(hotel_id=self.request.user.hotel_id)

    def _audit(self, action, obj, data=None):
        name = obj._meta.model_name
        data = data or {}
        if self.audit_values:
            changes = {key: str(value) for key, value in data.items()}
        else:
            changes = {"fields": sorted(data)} if data else {}
        audit.record(
            f"{name}.{action}",
            actor=self.request.user,
            hotel_id=self.request.user.hotel_id,
            obj=obj,
            changes=changes,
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
        data = serializer.validated_data
        if not self.audit_values:
            # Forms send every field back, so name only the ones that differ.
            data = {k: v for k, v in data.items() if getattr(serializer.instance, k) != v}
        obj = serializer.save()
        self._audit("updated", obj, data)

    @transaction.atomic
    def perform_destroy(self, instance):
        self._audit("deleted", instance)
        instance.delete()


class HotelEditable(HotelDetail):
    """For records that are deactivated rather than deleted."""

    http_method_names = ["get", "patch", "options"]
