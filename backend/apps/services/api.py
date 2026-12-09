from apps.audit import crud
from apps.core.api import HotelModelSerializer
from apps.localization.fields import I18nField

from .models import Service


class ServiceSerializer(HotelModelSerializer):
    name = I18nField()

    class Meta:
        model = Service
        fields = [
            "id",
            "code",
            "kind",
            "name",
            "price",
            "currency",
            "price_basis",
            "tax_category",
            "bookable_online",
            "is_active",
        ]
        extra_kwargs = {"price": {"min_value": 0}}


class ServiceList(crud.HotelList):
    queryset = Service.objects.all()
    serializer_class = ServiceSerializer
    required_permissions = {"GET": "services.view", "POST": "services.manage"}


class ServiceDetail(crud.HotelEditable):
    queryset = Service.objects.all()
    serializer_class = ServiceSerializer
    required_permissions = {"GET": "services.view", "PATCH": "services.manage"}
