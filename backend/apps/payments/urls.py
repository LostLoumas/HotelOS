from django.urls import path

from . import api

urlpatterns = [
    path("folios/<uuid:pk>", api.FolioView.as_view()),
    path("folio-charges/<uuid:pk>/reverse", api.ChargeReverse.as_view()),
    path("payments", api.PaymentList.as_view()),
    path("payments/<uuid:pk>", api.PaymentDetail.as_view()),
    path("payments/<uuid:pk>/confirm-offline", api.ConfirmOffline.as_view()),
    path("payments/<uuid:pk>/resolve", api.ResolveAttention.as_view()),
    path("payments/<uuid:pk>/refunds", api.PaymentRefunds.as_view()),
    path("refunds", api.RefundList.as_view()),
    path("refunds/<uuid:pk>/approve", api.RefundApprove.as_view()),
    path("payment-providers", api.ProviderList.as_view()),
    path("payment-providers/<slug:provider>", api.ProviderDetail.as_view()),
    path("payment-settings", api.PaymentSettingsView.as_view()),
    path("reconciliations", api.ReconciliationList.as_view()),
    path("reconciliation-sources", api.ReconciliationSources.as_view()),
    path("reconciliations/<uuid:pk>", api.ReconciliationDetail.as_view()),
    path("reconciliations/<uuid:pk>/match", api.ReconciliationMatch.as_view()),
    path("webhooks/payments/<slug:provider>/<uuid:account>", api.Webhook.as_view()),
    path("public/fake-payments/<uuid:pk>", api.FakeOutcome.as_view()),
]
