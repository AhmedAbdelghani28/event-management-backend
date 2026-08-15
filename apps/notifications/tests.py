from django.core import mail
from django.test import TestCase, override_settings

from .services import send_notification_email


class NotificationEmailServiceTests(TestCase):
    @override_settings(
        EMAIL_BACKEND="django.core.mail.backends.locmem.EmailBackend",
        DEFAULT_FROM_EMAIL="Event Management <no-reply@example.com>",
    )
    def test_send_notification_email(self):
        sent_count = send_notification_email(
            subject="Order confirmed",
            message="Your order is confirmed.",
            recipient_list=["customer@example.com"],
        )

        self.assertEqual(sent_count, 1)
        self.assertEqual(len(mail.outbox), 1)
        self.assertEqual(mail.outbox[0].subject, "Order confirmed")
        self.assertEqual(
            mail.outbox[0].to,
            ["customer@example.com"],
        )
