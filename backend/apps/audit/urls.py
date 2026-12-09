from django.urls import path

from . import api

urlpatterns = [path("audit-logs", api.AuditLogList.as_view())]
