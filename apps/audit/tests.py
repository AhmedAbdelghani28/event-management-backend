from django.contrib.auth import get_user_model
from django.test import RequestFactory, TestCase
from django.urls import reverse
from rest_framework import status
from rest_framework.test import APITestCase

from .models import AuditLog
from .services import record_audit_log

User = get_user_model()


class AuditLogModelTests(TestCase):
    def test_create_audit_log(self):
        actor = User.objects.create_user(
            username="auditactor",
            role=User.Role.SUPPORT,
        )

        audit_log = AuditLog.objects.create(
            actor=actor,
            action="payment.succeeded",
            target_type="payments.PaymentAttempt",
            target_id="123",
            metadata={
                "amount_cents": 2500,
            },
            request_method="POST",
            request_path="/api/payments/paymob/webhook/",
            ip_address="127.0.0.1",
            user_agent="test-client",
        )

        self.assertEqual(audit_log.actor, actor)
        self.assertEqual(audit_log.action, "payment.succeeded")
        self.assertEqual(
            audit_log.metadata["amount_cents"],
            2500,
        )


class AuditServiceTests(TestCase):
    def test_record_audit_log_with_target(self):
        actor = User.objects.create_user(
            username="auditserviceactor",
            role=User.Role.SUPPORT,
        )

        audit_log = record_audit_log(
            actor=actor,
            action="user.updated",
            target=actor,
            metadata={
                "field": "role",
            },
        )

        self.assertEqual(audit_log.actor, actor)
        self.assertEqual(audit_log.target_type, "accounts.User")
        self.assertEqual(audit_log.target_id, str(actor.id))
        self.assertEqual(audit_log.metadata["field"], "role")

    def test_record_audit_log_with_request_metadata(self):
        request = RequestFactory().post(
            "/api/events/",
            HTTP_USER_AGENT="audit-test-client",
            REMOTE_ADDR="127.0.0.1",
        )

        audit_log = record_audit_log(
            action="event.created",
            request=request,
        )

        self.assertEqual(audit_log.request_method, "POST")
        self.assertEqual(audit_log.request_path, "/api/events/")
        self.assertEqual(audit_log.ip_address, "127.0.0.1")
        self.assertEqual(audit_log.user_agent, "audit-test-client")


class AuditLogMiddlewareTests(APITestCase):
    def test_logs_authenticated_api_write_request(self):
        user = User.objects.create_user(
            username="middlewarecustomer",
            password="TestPass123!",
            role=User.Role.CUSTOMER,
        )

        self.client.force_authenticate(user=user)

        response = self.client.post(
            reverse("payment_start"),
            {},
            format="json",
        )

        self.assertEqual(
            response.status_code,
            status.HTTP_400_BAD_REQUEST,
        )
        self.assertTrue(
            AuditLog.objects.filter(
                actor=user,
                action="api.post",
                request_path="/api/payments/start/",
                metadata__status_code=status.HTTP_400_BAD_REQUEST,
            ).exists()
        )

    def test_does_not_log_api_read_request(self):
        user = User.objects.create_user(
            username="middlewaregetcustomer",
            role=User.Role.CUSTOMER,
        )

        self.client.force_authenticate(user=user)

        response = self.client.get(reverse("me"))

        self.assertEqual(
            response.status_code,
            status.HTTP_200_OK,
        )
        self.assertFalse(
            AuditLog.objects.filter(
                actor=user,
                action="api.get",
            ).exists()
        )
