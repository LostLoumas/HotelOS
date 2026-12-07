from django.db.models import Q
from rest_framework import generics

from apps.audit import crud
from apps.core.api import HotelModelSerializer

from .models import Guest


class GuestSerializer(HotelModelSerializer):
    class Meta:
        model = Guest
        fields = [
            "id",
            "full_name",
            "email",
            "phone",
            "nationality",
            "residence_country",
            "nif",
            "preferred_locale",
        ]


class GuestList(crud.HotelList):
    queryset = Guest.objects.all()
    serializer_class = GuestSerializer
    required_permissions = {"GET": "guests.view", "POST": "guests.manage"}
    pagination_class = generics.ListAPIView.pagination_class

    def get_queryset(self):
        queryset = super().get_queryset()
        if term := getattr(self.request, "query_params", {}).get("q", "").strip():
            queryset = queryset.filter(
                Q(full_name__icontains=term) | Q(email__icontains=term) | Q(phone__icontains=term)
            )
        return queryset


class GuestDetail(crud.HotelEditable):
    queryset = Guest.objects.all()
    serializer_class = GuestSerializer
    required_permissions = {"GET": "guests.view", "PATCH": "guests.manage"}
