from apps.accounts.views import MeView
from apps.audit.views import AuditLogListView
from apps.orders.views import (
    OrganizerOrderDetailsView,
    OrganizerOrderDetailsCsvView,
    OrganizerOrderDetailsPdfView,
    OrganizerOrderSummaryView,
)
from apps.payments.views import (
    PaymobWebhookView,
    PaymentStatusView,
    SimulateSuccessfulPaymentView,
    StartPaymentView,
)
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
        "api/audit/logs/",
        AuditLogListView.as_view(),
        name="audit_log_list",
    ),
    path(
        "api/payments/start/",
        StartPaymentView.as_view(),
        name="payment_start",
    ),
    path(
        "api/payments/simulate-success/",
        SimulateSuccessfulPaymentView.as_view(),
        name="payment_simulate_success",
    ),
    path(
        "api/payments/status/<int:payment_attempt_id>/",
        PaymentStatusView.as_view(),
        name="payment_status",
    ),
    path(
        "api/payments/paymob/webhook/",
        PaymobWebhookView.as_view(),
        name="paymob_webhook",
    ),
    path(
        "api/orders/organizer/summary/",
        OrganizerOrderSummaryView.as_view(),
        name="organizer_order_summary",
    ),
    path(
        "api/orders/organizer/details/",
        OrganizerOrderDetailsView.as_view(),
        name="organizer_order_details",
    ),
    path(
        "api/orders/organizer/details.csv",
        OrganizerOrderDetailsCsvView.as_view(),
        name="organizer_order_details_csv",
    ),
    path(
        "api/orders/organizer/details.pdf",
        OrganizerOrderDetailsPdfView.as_view(),
        name="organizer_order_details_pdf",
    ),
]
