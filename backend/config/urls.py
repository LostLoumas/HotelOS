from django.urls import include, path
from drf_spectacular.views import SpectacularAPIView

api = [
    path("", include("apps.core.urls")),
    path("", include("apps.audit.urls")),
    path("", include("apps.localization.urls")),
    path("", include("apps.hotels.urls")),
    path("", include("apps.accounts.urls")),
    path("schema", SpectacularAPIView.as_view(permission_classes=[]), name="schema"),
]

urlpatterns = [path("api/v1/", include(api))]
