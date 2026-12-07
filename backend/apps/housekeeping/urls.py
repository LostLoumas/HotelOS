from django.urls import path

from . import api

urlpatterns = [
    path("housekeeping/tasks", api.TaskList.as_view()),
    path("housekeeping/tasks/<uuid:pk>", api.TaskDetail.as_view()),
    path("housekeeping/tasks/<uuid:pk>/status", api.TaskStatus.as_view()),
    path("housekeeping/tasks/<uuid:pk>/inspection", api.TaskInspection.as_view()),
    path("housekeeping/schedule", api.Schedule.as_view()),
    path("housekeeping/rooms", api.Board.as_view()),
    path("housekeeping/staff", api.Staff.as_view()),
]
