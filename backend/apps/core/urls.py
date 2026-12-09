from django.urls import path

from . import views

urlpatterns = [
    path("health/live", views.LiveView.as_view()),
    path("health/ready", views.ReadyView.as_view()),
    path("health/jobs", views.JobsView.as_view()),
]
