from datetime import timedelta

from django.contrib.auth import get_user_model
from django.db import IntegrityError, transaction
from django.test import TestCase
from django.utils import timezone

from apps.events.models import Event, TicketType
from apps.reservations.models import Reservation

from .models import PaymentAttempt


User = get_user_model()


class PaymentAttemptModelTests(TestCase):
    def test_payment_amount_must_be_positive(self):
        organizer = User.objects.create_user(
            username="paymentamountorganizer",
            role=User.Role.ORGANIZER,
        )

        customer = User.objects.create_user(
            username="paymentamountcustomer",
            role=User.Role.CUSTOMER,
        )

        now = timezone.now()

        event = Event.objects.create(
            organizer=organizer,
            title="Payment Amount Test",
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

        with self.assertRaises(IntegrityError):
            with transaction.atomic():
                PaymentAttempt.objects.create(
                    reservation=reservation,
                    idempotency_key="payment-amount-test-key",
                    merchant_reference="payment-amount-test-reference",
                    amount_cents=0,
                )