from django.urls import path

from . import api

urlpatterns = [
    path("fiscal-documents", api.DocumentList.as_view()),
    path("fiscal-documents/<uuid:pk>", api.DocumentDetail.as_view()),
    path("fiscal-documents/<uuid:pk>/record", api.Record.as_view()),
    path("fiscal-documents/<uuid:pk>/credit-note", api.CreditNote.as_view()),
    path("fiscal-documents/<uuid:pk>/retry", api.Retry.as_view()),
    path("fiscal-documents/<uuid:pk>/discard", api.Discard.as_view()),
    path("folios/<uuid:pk>/fiscal-documents", api.FolioDocuments.as_view()),
    path("fiscal/provider", api.Provider.as_view()),
    path("fiscal/report", api.Report.as_view()),
    path("fiscal/exports/saft", api.SaftExport.as_view()),
]
