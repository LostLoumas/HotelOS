"""Staff actions on a booking's bill that need to know the booking."""

from django.shortcuts import get_object_or_404
from drf_spectacular.utils import OpenApiParameter, extend_schema
from rest_framework import serializers
from rest_framework.response import Response
from rest_framework.views import APIView

from apps.payments.api import FolioSerializer, PaymentSerializer
from apps.payments.models import Folio, Method

from . import billing


class TakePaymentSerializer(serializers.Serializer):
    amount = serializers.DecimalField(max_digits=14, decimal_places=2)
    method = serializers.ChoiceField(choices=Method)
    reference = serializers.CharField(max_length=100, required=False, allow_blank=True)


class FolioPayments(APIView):
    required_permissions = {"POST": "payments.take"}

    @extend_schema(
        parameters=[OpenApiParameter("Idempotency-Key", str, "header", required=True)],
        request=TakePaymentSerializer,
        responses={201: PaymentSerializer},
    )
    def post(self, request, pk):
        serializer = TakePaymentSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        payment = billing.take_payment(
            request.user.hotel_id,
            pk,
            serializer.validated_data,
            request.headers.get("Idempotency-Key", ""),
            request.user,
        )
        return Response(PaymentSerializer(payment).data, status=201)


class ChargeRequestSerializer(serializers.Serializer):
    service = serializers.UUIDField()
    quantity = serializers.IntegerField(min_value=1, max_value=999)


class FolioCharges(APIView):
    required_permissions = {"POST": "charges.post"}

    @extend_schema(request=ChargeRequestSerializer, responses={201: FolioSerializer})
    def post(self, request, pk):
        serializer = ChargeRequestSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        billing.add_charge(
            request.user.hotel_id,
            pk,
            serializer.validated_data["service"],
            serializer.validated_data["quantity"],
            request.user,
        )
        folio = get_object_or_404(Folio, pk=pk, hotel_id=request.user.hotel_id)
        return Response(FolioSerializer(folio).data, status=201)
