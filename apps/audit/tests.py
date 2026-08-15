from django.contrib.auth import get_user_model
from django.test import RequestFactory, TestCase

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
