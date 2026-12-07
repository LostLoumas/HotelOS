from django.urls import path

from . import api

urlpatterns = [path("folios/<uuid:pk>", api.FolioView.as_view())]
