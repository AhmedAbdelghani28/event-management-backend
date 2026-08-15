from django.contrib.auth import get_user_model
from django.test import TestCase

from .models import AuditLog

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
