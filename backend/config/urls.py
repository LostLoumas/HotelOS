from django.conf import settings
from django.conf.urls.static import static
from django.urls import include, path
from drf_spectacular.views import SpectacularAPIView

api = [
    path("", include("apps.core.urls")),
    path("", include("apps.audit.urls")),
    path("", include("apps.localization.urls")),
    path("", include("apps.hotels.urls")),
    path("", include("apps.accounts.urls")),
    path("", include("apps.rooms.urls")),
    path("", include("apps.taxation.urls")),
    path("", include("apps.services.urls")),
    path("", include("apps.pricing.urls")),
    path("", include("apps.guests.urls")),
    path("", include("apps.payments.urls")),
    path("", include("apps.invoicing.urls")),
    path("", include("apps.website.urls")),
    path("", include("apps.reservations.urls")),
    path("", include("apps.maintenance.urls")),
    path("", include("apps.housekeeping.urls")),
    path("", include("apps.privacy.urls")),
    path("", include("apps.analytics.urls")),
    path("schema", SpectacularAPIView.as_view(permission_classes=[]), name="schema"),
]

urlpatterns = [path("api/v1/", include(api))]
# Development only (returns nothing when DEBUG is off): production serves media from storage.
urlpatterns += static(settings.MEDIA_URL, document_root=settings.MEDIA_ROOT)
