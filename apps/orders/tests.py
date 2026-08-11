from datetime import timedelta
from django.contrib.auth import get_user_model
from django.db import IntegrityError, transaction
from django.test import TestCase
from django.utils import timezone
from .models import Order, Ticket
from apps.events.models import Event, TicketType
from apps.payments.models import PaymentAttempt
from apps.reservations.models import Reservation
from .services import _generate_ticket_code
from apps.reconciliation.models import Reconciliation
User = get_user_model()
from .services import (
    _create_order_for_successful_payment,
    _generate_ticket_code,
    calculate_order_amounts,
)

class OrderModelTests(TestCase):
    def test_order_gross_amount_must_be_positive(self):
        organizer = User.objects.create_user(
            username="ordergrossorganizer",
            role=User.Role.ORGANIZER,
        )

        customer = User.objects.create_user(
            username="ordergrosscustomer",
            role=User.Role.CUSTOMER,
        )

        now = timezone.now()

        event = Event.objects.create(
            organizer=organizer,
            title="Order Gross Amount Test",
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
            idempotency_key="order-gross-payment-key",
            merchant_reference="order-gross-payment-reference",
            amount_cents=2500,
            status=PaymentAttempt.Status.SUCCESSFUL,
        )

        with self.assertRaises(IntegrityError):
            with transaction.atomic():
                Order.objects.create(
                    reservation=reservation,
                    payment_attempt=payment_attempt,
                    gross_amount_cents=0,
                    platform_fee_cents=0,
                    organizer_net_cents=0,
                )

    def test_order_platform_fee_cannot_be_negative(self):
        organizer = User.objects.create_user(
            username="orderfeeorganizer",
            role=User.Role.ORGANIZER,
        )

        customer = User.objects.create_user(
            username="orderfeecustomer",
            role=User.Role.CUSTOMER,
        )

        now = timezone.now()

        event = Event.objects.create(
            organizer=organizer,
            title="Order Platform Fee Test",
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
            idempotency_key="order-fee-payment-key",
            merchant_reference="order-fee-payment-reference",
            amount_cents=2500,
            status=PaymentAttempt.Status.SUCCESSFUL,
        )

        with self.assertRaises(IntegrityError):
            with transaction.atomic():
                Order.objects.create(
                    reservation=reservation,
                    payment_attempt=payment_attempt,
                    gross_amount_cents=2500,
                    platform_fee_cents=-100,
                    organizer_net_cents=2600,
                )

    def test_order_organizer_net_cannot_be_negative(self):
        organizer = User.objects.create_user(
            username="ordernetorganizer",
            role=User.Role.ORGANIZER,
        )

        customer = User.objects.create_user(
            username="ordnetcustomer",
            role=User.Role.CUSTOMER,
        )

        now = timezone.now()

        event = Event.objects.create(
            organizer=organizer,
            title="Order Organizer Net Test",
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
            idempotency_key="order-net-payment-key",
            merchant_reference="order-net-payment-reference",
            amount_cents=2500,
            status=PaymentAttempt.Status.SUCCESSFUL,
        )

        with self.assertRaises(IntegrityError):
            with transaction.atomic():
                Order.objects.create(
                    reservation=reservation,
                    payment_attempt=payment_attempt,
                    gross_amount_cents=2500,
                    platform_fee_cents=2600,
                    organizer_net_cents=-100,
                )

    def test_order_amounts_must_balance(self):
        organizer = User.objects.create_user(
            username="orderbalanceorganizer",
            role=User.Role.ORGANIZER,
        )

        customer = User.objects.create_user(
            username="orderbalancecustomer",
            role=User.Role.CUSTOMER,
        )

        now = timezone.now()

        event = Event.objects.create(
            organizer=organizer,
            title="Order Balance Test",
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
            idempotency_key="order-balance-payment-key",
            merchant_reference="order-balance-payment-reference",
            amount_cents=2500,
            status=PaymentAttempt.Status.SUCCESSFUL,
        )

        with self.assertRaises(IntegrityError):
            with transaction.atomic():
                Order.objects.create(
                    reservation=reservation,
                    payment_attempt=payment_attempt,
                    gross_amount_cents=2500,
                    platform_fee_cents=500,
                    organizer_net_cents=1500,
                )


class TicketModelTests(TestCase):
    def test_ticket_code_must_be_unique(self):
        organizer = User.objects.create_user(
            username="ticketcodeorganizer",
            role=User.Role.ORGANIZER,
        )

        customer = User.objects.create_user(
            username="ticketcodecustomer",
            role=User.Role.CUSTOMER,
        )

        now = timezone.now()

        event = Event.objects.create(
            organizer=organizer,
            title="Ticket Code Test",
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
            idempotency_key="ticket-code-payment-key",
            merchant_reference="ticket-code-payment-reference",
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

        Ticket.objects.create(
            order=order,
            ticket_type=ticket_type,
            code="ticket-code-123",
        )

        with self.assertRaises(IntegrityError):
            with transaction.atomic():
                Ticket.objects.create(
                    order=order,
                    ticket_type=ticket_type,
                    code="ticket-code-123",
                )

    def test_generate_ticket_code(self):
        first_code = _generate_ticket_code()
        second_code = _generate_ticket_code()

        self.assertTrue(first_code.startswith("ticket_"))
        self.assertTrue(second_code.startswith("ticket_"))
        self.assertNotEqual(first_code, second_code)
class OrderServiceTests(TestCase):
    def test_calculate_order_amounts_uses_fixed_platform_fee(self):
        amounts = calculate_order_amounts(
            gross_amount_cents=7500,
        )

        self.assertEqual(
            amounts["gross_amount_cents"],
            7500,
        )

        self.assertEqual(
            amounts["platform_fee_cents"],
            500,
        )

        self.assertEqual(
            amounts["organizer_net_cents"],
            7000,
        )

    def test_calculate_order_amounts_caps_fee_at_gross_amount(self):
        amounts = calculate_order_amounts(
            gross_amount_cents=300,
        )

        self.assertEqual(
            amounts["gross_amount_cents"],
            300,
        )

        self.assertEqual(
            amounts["platform_fee_cents"],
            300,
        )

        self.assertEqual(
            amounts["organizer_net_cents"],
            0,
        )

    def test_create_order_for_successful_payment_creates_order_tickets_and_reconciliation(self):
        organizer = User.objects.create_user(
            username="successfulorderorganizer",
            role=User.Role.ORGANIZER,
        )

        customer = User.objects.create_user(
            username="successfulordercustomer",
            role=User.Role.CUSTOMER,
        )

        now = timezone.now()

        event = Event.objects.create(
            organizer=organizer,
            title="Successful Order Creation Test",
            status=Event.Status.PUBLISHED,
            starts_at=now + timedelta(days=1),
            ends_at=now + timedelta(days=1, hours=2),
        )

        ticket_type = TicketType.objects.create(
            event=event,
            name="General Admission",
            price_cents=2500,
            total_quantity=100,
            sold_quantity=3,
        )

        reservation = Reservation.objects.create(
            customer=customer,
            ticket_type=ticket_type,
            quantity=3,
            status=Reservation.Status.CONFIRMED,
            expires_at=now + timedelta(minutes=10),
        )

        payment_attempt = PaymentAttempt.objects.create(
            reservation=reservation,
            idempotency_key="successful-order-key",
            merchant_reference="successful-order-reference",
            amount_cents=7500,
            status=PaymentAttempt.Status.SUCCESSFUL,
        )

        order = _create_order_for_successful_payment(
            reservation=reservation,
            payment_attempt=payment_attempt,
        )

        self.assertEqual(
            order.status,
            Order.Status.CONFIRMED,
        )

        self.assertEqual(
            order.gross_amount_cents,
            7500,
        )

        self.assertEqual(
            order.platform_fee_cents,
            500,
        )

        self.assertEqual(
            order.organizer_net_cents,
            7000,
        )

        self.assertEqual(
            Ticket.objects.filter(order=order).count(),
            3,
        )

        self.assertTrue(
            Reconciliation.objects.filter(
                order=order,
                status=Reconciliation.Status.NOT_RECONCILED,
            ).exists()
        )
