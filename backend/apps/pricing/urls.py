from django.urls import path

from . import api

urlpatterns = [
    pattern
    for name, (list_view, detail_view) in api.RESOURCES.items()
    for pattern in (
        path(name, list_view.as_view()),
        path(f"{name}/<uuid:pk>", detail_view.as_view()),
    )
]
