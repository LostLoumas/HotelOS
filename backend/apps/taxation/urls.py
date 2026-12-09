from django.urls import path

from . import api

urlpatterns = [
    path("tax/jurisdictions", api.JurisdictionList.as_view()),
    path("tax/categories", api.TaxCategoryList.as_view()),
    path("tax/rates", api.TaxRateList.as_view()),
    path("tax/rates/<uuid:pk>", api.TaxRateDetail.as_view()),
    path("tax/rates/<uuid:pk>/verify", api.TaxRateVerify.as_view()),
    path("tax/tourist-rules", api.TouristRuleList.as_view()),
    path("tax/tourist-rules/<uuid:pk>", api.TouristRuleDetail.as_view()),
    path("tax/tourist-rules/<uuid:pk>/verify", api.TouristRuleVerify.as_view()),
]
