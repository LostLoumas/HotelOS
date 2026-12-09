from django.urls import path

from . import api

urlpatterns = [
    path("auth/csrf", api.CsrfView.as_view()),
    path("auth/login", api.LoginView.as_view()),
    path("auth/refresh", api.RefreshView.as_view()),
    path("auth/logout", api.LogoutView.as_view()),
    path("auth/password/forgot", api.ForgotPasswordView.as_view()),
    path("auth/password/reset", api.ResetPasswordView.as_view()),
    path("auth/2fa/setup", api.TwoFactorSetupView.as_view()),
    path("auth/2fa/verify", api.TwoFactorVerifyView.as_view()),
    path("auth/me", api.MeView.as_view()),
    path("auth/sessions", api.SessionList.as_view()),
    path("auth/sessions/<uuid:pk>", api.SessionDetail.as_view()),
    path("users", api.StaffList.as_view()),
    path("users/<uuid:pk>", api.StaffDetail.as_view()),
    path("users/<uuid:pk>/reset-2fa", api.StaffReset2FA.as_view()),
    path("roles", api.RoleList.as_view()),
    path("roles/<uuid:pk>", api.RoleDetail.as_view()),
]
