from django.urls import path

from . import api

urlpatterns = [
    path("public/hotel", api.PublicHotelView.as_view()),
    path("public/i18n/locales", api.PublicLocalesView.as_view()),
    path("setup/status", api.SetupStatusView.as_view()),
    path("setup", api.SetupView.as_view()),
    path("hotel", api.HotelView.as_view()),
    path("hotel/settings", api.HotelSettingsView.as_view()),
    path("exchange-rates", api.ExchangeRateList.as_view()),
]
