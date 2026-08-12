from apps.accounts.views import MeView
from apps.payments.views import StartPaymentView
from django.contrib import admin
from django.urls import path
from rest_framework_simplejwt.views import (
    TokenObtainPairView,
    TokenRefreshView,
)

urlpatterns = [
    path("admin/", admin.site.urls),

    path(
        "api/auth/login/",
        TokenObtainPairView.as_view(),
        name="token_obtain_pair",
    ),
    path(
        "api/auth/refresh/",
        TokenRefreshView.as_view(),
        name="token_refresh",
    ),
    path(
        "api/auth/me/",
        MeView.as_view(),
        name="me",
    ),
    path(
        "api/payments/start/",
        StartPaymentView.as_view(),
        name="payment_start",
    ),
]
