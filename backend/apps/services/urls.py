from django.urls import path

from . import api

urlpatterns = [
    path("services", api.ServiceList.as_view()),
    path("services/<uuid:pk>", api.ServiceDetail.as_view()),
]
