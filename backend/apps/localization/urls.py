from django.urls import path

from . import api

urlpatterns = [path("countries/<str:code>/profile", api.CountryProfileView.as_view())]
