from django.urls import path

from . import api, billing_api, public_api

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
    path("folios/<uuid:pk>/payments", billing_api.FolioPayments.as_view()),
    path("folios/<uuid:pk>/charges", billing_api.FolioCharges.as_view()),
    path("public/room-categories", public_api.CategoryList.as_view()),
    path("public/room-categories/<slug:slug>", public_api.CategoryDetail.as_view()),
    path("public/room-categories/<slug:slug>/calendar", public_api.CategoryCalendar.as_view()),
    path("public/services", public_api.ServiceList.as_view()),
    path("public/availability", public_api.Availability.as_view()),
    path("public/quotes", public_api.Quotes.as_view()),
    path("public/holds", public_api.Holds.as_view()),
    path("public/holds/<str:token>", public_api.HoldDetail.as_view()),
    path("public/bookings", public_api.Bookings.as_view()),
    path("public/bookings/<str:reference>", public_api.BookingDetail.as_view()),
    path("public/bookings/<str:reference>/cancel", public_api.BookingCancel.as_view()),
    path("public/bookings/<str:reference>/payments", public_api.BookingPayments.as_view()),
    path("public/payments/<uuid:pk>/status", public_api.PaymentStatus.as_view()),
    path("public/booking-links", public_api.BookingLinks.as_view()),
]
