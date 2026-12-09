from django.urls import path

from . import api

urlpatterns = [
    path("guests", api.GuestList.as_view()),
    path("guests/<uuid:pk>", api.GuestDetail.as_view()),
    path("guests/<uuid:pk>/documents", api.DocumentList.as_view()),
    path("guests/<uuid:pk>/documents/<uuid:doc>", api.DocumentDetail.as_view()),
    path("guests/<uuid:pk>/documents/<uuid:doc>/reveal", api.DocumentReveal.as_view()),
]
