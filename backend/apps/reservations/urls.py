from django.urls import path

from . import api

urlpatterns = [
    path("availability", api.AvailabilityView.as_view()),
    path("quotes", api.QuoteView.as_view()),
    path("reservations", api.ReservationList.as_view()),
    path("reservations/<uuid:pk>", api.ReservationDetail.as_view()),
    path("reservations/<uuid:pk>/confirm", api.ConfirmView.as_view()),
    path("reservations/<uuid:pk>/cancel", api.CancelView.as_view()),
    path("reservations/<uuid:pk>/notes", api.NoteList.as_view()),
    path("reservation-rooms/<uuid:pk>", api.RoomLineView.as_view()),
    path("reservation-rooms/<uuid:pk>/assign", api.AssignView.as_view()),
    path("calendar", api.CalendarView.as_view()),
]
