from django.core import mail
from django.contrib.auth import get_user_model
from django.test import TestCase, override_settings
from django.utils import timezone
from datetime import timedelta

from apps.events.models import Event, TicketType
from apps.audit.models import AuditLog
from apps.orders.models import Order
from apps.payments.models import PaymentAttempt
from apps.reservations.models import Reservation
from .services import (
    send_notification_email,
    send_order_confirmed_email,
    send_payment_failed_email,
    send_reservation_expired_email,
)

User = get_user_model()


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

    @override_settings(
        EMAIL_BACKEND="django.core.mail.backends.locmem.EmailBackend",
        DEFAULT_FROM_EMAIL="Event Management <no-reply@example.com>",
    )
    def test_send_order_confirmed_email(self):
        organizer = User.objects.create_user(
            username="notificationorganizer",
            role=User.Role.ORGANIZER,
        )

        customer = User.objects.create_user(
            username="notificationcustomer",
            email="notification@example.com",
            role=User.Role.CUSTOMER,
        )

        now = timezone.now()

        event = Event.objects.create(
            organizer=organizer,
            title="Notification Event",
            status=Event.Status.PUBLISHED,
            starts_at=now + timedelta(days=1),
            ends_at=now + timedelta(days=1, hours=2),
        )

        ticket_type = TicketType.objects.create(
            event=event,
            name="General Admission",
            price_cents=2500,
            total_quantity=100,
            sold_quantity=1,
        )

        reservation = Reservation.objects.create(
            customer=customer,
            ticket_type=ticket_type,
            quantity=1,
            status=Reservation.Status.CONFIRMED,
            expires_at=now + timedelta(minutes=10),
        )

        payment_attempt = PaymentAttempt.objects.create(
            reservation=reservation,
            idempotency_key="notification-payment-key",
            merchant_reference="notification-payment-reference",
            amount_cents=2500,
            status=PaymentAttempt.Status.SUCCESSFUL,
        )

        order = Order.objects.create(
            reservation=reservation,
            payment_attempt=payment_attempt,
            gross_amount_cents=2500,
            platform_fee_cents=500,
            organizer_net_cents=2000,
        )

        sent_count = send_order_confirmed_email(order=order)

        self.assertEqual(sent_count, 1)
        self.assertEqual(len(mail.outbox), 1)
        self.assertEqual(
            mail.outbox[0].to,
            ["notification@example.com"],
        )
        self.assertIn("Notification Event", mail.outbox[0].subject)
        self.assertTrue(
            AuditLog.objects.filter(
                actor=customer,
                action="notification.order_confirmation.sent",
                target_type="orders.Order",
                target_id=str(order.id),
                metadata__recipient="notification@example.com",
            ).exists()
        )

    @override_settings(
        EMAIL_BACKEND="django.core.mail.backends.locmem.EmailBackend",
        DEFAULT_FROM_EMAIL="Event Management <no-reply@example.com>",
    )
    def test_send_payment_failed_email(self):
        organizer = User.objects.create_user(
            username="failednotificationorganizer",
            role=User.Role.ORGANIZER,
        )

        customer = User.objects.create_user(
            username="failednotificationcustomer",
            email="failednotification@example.com",
            role=User.Role.CUSTOMER,
        )

        now = timezone.now()

        event = Event.objects.create(
            organizer=organizer,
            title="Failed Notification Event",
            status=Event.Status.PUBLISHED,
            starts_at=now + timedelta(days=1),
            ends_at=now + timedelta(days=1, hours=2),
        )

        ticket_type = TicketType.objects.create(
            event=event,
            name="General Admission",
            price_cents=2500,
            total_quantity=100,
            held_quantity=1,
        )

        reservation = Reservation.objects.create(
            customer=customer,
            ticket_type=ticket_type,
            quantity=1,
            status=Reservation.Status.ACTIVE,
            expires_at=now + timedelta(minutes=10),
        )

        payment_attempt = PaymentAttempt.objects.create(
            reservation=reservation,
            idempotency_key="failed-notification-payment-key",
            merchant_reference="failed-notification-payment-reference",
            amount_cents=2500,
            status=PaymentAttempt.Status.FAILED,
        )

        sent_count = send_payment_failed_email(
            payment_attempt=payment_attempt,
        )

        self.assertEqual(sent_count, 1)
        self.assertEqual(len(mail.outbox), 1)
        self.assertEqual(
            mail.outbox[0].to,
            ["failednotification@example.com"],
        )
        self.assertIn("Payment failed", mail.outbox[0].subject)
        self.assertTrue(
            AuditLog.objects.filter(
                actor=customer,
                action="notification.payment_failed.sent",
                target_type="payments.PaymentAttempt",
                target_id=str(payment_attempt.id),
                metadata__recipient="failednotification@example.com",
            ).exists()
        )

    @override_settings(
        EMAIL_BACKEND="django.core.mail.backends.locmem.EmailBackend",
        DEFAULT_FROM_EMAIL="Event Management <no-reply@example.com>",
    )
    def test_send_reservation_expired_email(self):
        organizer = User.objects.create_user(
            username="expirednotificationorganizer",
            role=User.Role.ORGANIZER,
        )

        customer = User.objects.create_user(
            username="expirednotificationcustomer",
            email="expirednotification@example.com",
            role=User.Role.CUSTOMER,
        )

        now = timezone.now()

        event = Event.objects.create(
            organizer=organizer,
            title="Expired Notification Event",
            status=Event.Status.PUBLISHED,
            starts_at=now + timedelta(days=1),
            ends_at=now + timedelta(days=1, hours=2),
        )

        ticket_type = TicketType.objects.create(
            event=event,
            name="General Admission",
            price_cents=2500,
            total_quantity=100,
            held_quantity=1,
        )

        reservation = Reservation.objects.create(
            customer=customer,
            ticket_type=ticket_type,
            quantity=1,
            status=Reservation.Status.EXPIRED,
            expires_at=now - timedelta(minutes=10),
        )

        sent_count = send_reservation_expired_email(
            reservation=reservation,
        )

        self.assertEqual(sent_count, 1)
        self.assertEqual(len(mail.outbox), 1)
        self.assertEqual(
            mail.outbox[0].to,
            ["expirednotification@example.com"],
        )
        self.assertIn("Reservation expired", mail.outbox[0].subject)
        self.assertTrue(
            AuditLog.objects.filter(
                actor=customer,
                action="notification.reservation_expired.sent",
                target_type="reservations.Reservation",
                target_id=str(reservation.id),
                metadata__recipient="expirednotification@example.com",
            ).exists()
        )
