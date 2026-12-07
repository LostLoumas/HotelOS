from django.urls import path

from . import api

urlpatterns = [
    path("data-requests", api.RequestList.as_view()),
    path("data-requests/<uuid:pk>/export", api.Export.as_view()),
    path("data-requests/<uuid:pk>/anonymise", api.Anonymise.as_view()),
    path("data-requests/<uuid:pk>/resolve", api.Resolve.as_view()),
]
