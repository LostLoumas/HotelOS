from django.urls import path

from . import api

urlpatterns = [
    path("public/site", api.PublicSiteView.as_view()),
    path("website", api.SiteView.as_view()),
    path("website/photos", api.SitePhotoList.as_view()),
    path("website/photos/<uuid:pk>", api.SitePhotoDetail.as_view()),
    path("website/testimonials", api.TestimonialList.as_view()),
    path("website/testimonials/<uuid:pk>", api.TestimonialDetail.as_view()),
    path("website/go-live", api.GoLiveView.as_view()),
]
