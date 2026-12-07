from django.conf import settings
from django.core.cache import cache
from django.db import connection
from drf_spectacular.utils import extend_schema
from rest_framework import serializers
from rest_framework.permissions import AllowAny
from rest_framework.response import Response
from rest_framework.views import APIView

from . import outbox, tasks


class HealthSerializer(serializers.Serializer):
    status = serializers.CharField()


class PublicAPIView(APIView):
    authentication_classes = []
    permission_classes = [AllowAny]


class LiveView(PublicAPIView):
    @extend_schema(responses=HealthSerializer)
    def get(self, request):
        return Response({"status": "ok"})


class ReadyView(PublicAPIView):
    @extend_schema(responses=HealthSerializer)
    def get(self, request):
        with connection.cursor() as cursor:
            cursor.execute("SELECT 1")
        cache.set("ready", 1, 5)  # raises when the cache server is unreachable
        return Response({"status": "ok"})


class JobsView(PublicAPIView):
    """For uptime monitoring: 503 when emails and other background work are not getting done."""

    @extend_schema(responses={200: HealthSerializer, 503: HealthSerializer})
    def get(self, request):
        bad = any(outbox.problems().values())
        if not settings.CELERY_TASK_ALWAYS_EAGER:
            bad = bad or not cache.get(tasks.HEARTBEAT)
        return Response({"status": "failing" if bad else "ok"}, status=503 if bad else 200)
