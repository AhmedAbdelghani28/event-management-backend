from datetime import timedelta

from django.contrib.auth import get_user_model
from django.db import IntegrityError, transaction
from django.test import TestCase
from django.utils import timezone

from apps.events.models import Event, TicketType
from apps.orders.models import Order
from apps.payments.models import PaymentAttempt
from apps.reservations.models import Reservation

from .models import Reconciliation


User = get_user_model()


class ReconciliationModelTests(TestCase):
    def test_provider_amount_cannot_be_negative(self):
        organizer = User.objects.create_user(
            username="reconciliationamountorganizer",
            role=User.Role.ORGANIZER,
        )

        customer = User.objects.create_user(
            username="reconciliationamountcustomer",
            role=User.Role.CUSTOMER,
        )

        now = timezone.now()

        event = Event.objects.create(
            organizer=organizer,
            title="Reconciliation Amount Test",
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
            idempotency_key="reconciliation-amount-key",
            merchant_reference="reconciliation-amount-reference",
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

        with self.assertRaises(IntegrityError):
            with transaction.atomic():
                Reconciliation.objects.create(
                    order=order,
                    provider_amount_cents=-100,
                )