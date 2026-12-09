from django.urls import path

from . import api

urlpatterns = [
    path("analytics/operations", api.Operations.as_view()),
    path("analytics/financial", api.Financial.as_view()),
    path("analytics/performance", api.Performance.as_view()),
    path("analytics/activity", api.Activity.as_view()),
    path("analytics/export", api.Export.as_view()),
]
