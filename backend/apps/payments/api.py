from django.shortcuts import get_object_or_404
from drf_spectacular.utils import extend_schema
from rest_framework import serializers
from rest_framework.response import Response
from rest_framework.views import APIView

from . import services
from .models import Folio, FolioCharge


class FolioChargeSerializer(serializers.ModelSerializer):
    class Meta:
        model = FolioCharge
        fields = [
            "id",
            "type",
            "service_date",
            "quantity",
            "unit_price",
            "net",
            "tax",
            "gross",
            "reverses",
        ]


class FolioSerializer(serializers.ModelSerializer):
    charges = FolioChargeSerializer(many=True)
    balance = serializers.SerializerMethodField()

    class Meta:
        model = Folio
        fields = ["id", "reservation", "currency", "status", "charges", "balance"]

    def get_balance(self, folio) -> str:
        return f"{services.balance(folio):.2f}"


class FolioView(APIView):
    required_permissions = {"GET": "payments.view"}

    @extend_schema(responses=FolioSerializer)
    def get(self, request, pk):
        folio = get_object_or_404(Folio, pk=pk, hotel_id=request.user.hotel_id)
        return Response(FolioSerializer(folio).data)
