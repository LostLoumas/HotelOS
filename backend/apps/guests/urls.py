from django.urls import path

from . import api

urlpatterns = [
    path("guests", api.GuestList.as_view()),
    path("guests/<uuid:pk>", api.GuestDetail.as_view()),
]
