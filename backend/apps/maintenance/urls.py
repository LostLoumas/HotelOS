from django.urls import path

from . import api

urlpatterns = [
    path("maintenance/requests", api.MaintenanceList.as_view()),
    path("maintenance/requests/<uuid:pk>", api.MaintenanceDetail.as_view()),
    path("maintenance/requests/<uuid:pk>/block", api.BlockView.as_view()),
    path("maintenance/requests/<uuid:pk>/comments", api.CommentList.as_view()),
    path("maintenance/staff", api.StaffList.as_view()),
]
