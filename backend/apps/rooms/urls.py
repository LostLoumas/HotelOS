from django.urls import path

from . import api

urlpatterns = [
    path("amenities", api.AmenityList.as_view()),
    path("amenities/<uuid:pk>", api.AmenityDetail.as_view()),
    path("room-categories", api.CategoryList.as_view()),
    path("room-categories/<uuid:pk>", api.CategoryDetail.as_view()),
    path("room-categories/<uuid:pk>/photos", api.PhotoUpload.as_view()),
    path("photos/<uuid:pk>", api.PhotoDetail.as_view()),
    path("rooms", api.RoomList.as_view()),
    path("rooms/<uuid:pk>", api.RoomDetail.as_view()),
]
