from datetime import timedelta
from django.contrib.auth import get_user_model
from django.core import mail
from django.db import IntegrityError, transaction
from django.test import TestCase, override_settings
from django.urls import reverse
from django.utils import timezone
from rest_framework import status
from rest_framework.test import APITestCase
from .models import Order, Ticket
from .reports import build_organizer_order_details_pdf
from apps.audit.models import AuditLog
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
    get_organizer_order_details,
    get_organizer_order_summary,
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


class OrderReportTests(TestCase):
    def test_build_organizer_order_details_pdf_returns_pdf_bytes(self):
        pdf_bytes = build_organizer_order_details_pdf(
            details=[
                {
                    "order_id": 1,
                    "event_title": "PDF Event",
                    "ticket_type_name": "General Admission",
                    "customer_username": "pdfcustomer",
                    "quantity": 2,
                    "gross_amount_cents": 5000,
                    "platform_fee_cents": 500,
                    "organizer_net_cents": 4500,
                    "payment_status": PaymentAttempt.Status.SUCCESSFUL,
                }
            ]
        )

        self.assertTrue(pdf_bytes.startswith(b"%PDF"))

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

    @override_settings(
        EMAIL_BACKEND="django.core.mail.backends.locmem.EmailBackend",
    )
    def test_create_order_for_successful_payment_creates_order_tickets_and_reconciliation(self):
        organizer = User.objects.create_user(
            username="successfulorderorganizer",
            role=User.Role.ORGANIZER,
        )

        customer = User.objects.create_user(
            username="successfulordercustomer",
            email="successfulordercustomer@example.com",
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
        self.assertEqual(len(mail.outbox), 1)
        self.assertEqual(
            mail.outbox[0].to,
            ["successfulordercustomer@example.com"],
        )
        self.assertTrue(
            AuditLog.objects.filter(
                actor=customer,
                action="order.created",
                target_type="orders.Order",
                target_id=str(order.id),
                metadata__ticket_count=3,
                metadata__gross_amount_cents=7500,
            ).exists()
        )

    def test_get_organizer_order_summary_scopes_to_organizer(self):
        organizer = User.objects.create_user(
            username="summaryorganizer",
            role=User.Role.ORGANIZER,
        )

        other_organizer = User.objects.create_user(
            username="summaryotherorganizer",
            role=User.Role.ORGANIZER,
        )

        customer = User.objects.create_user(
            username="summarycustomer",
            role=User.Role.CUSTOMER,
        )

        now = timezone.now()

        event = Event.objects.create(
            organizer=organizer,
            title="Summary Event",
            status=Event.Status.PUBLISHED,
            starts_at=now + timedelta(days=1),
            ends_at=now + timedelta(days=1, hours=2),
        )

        other_event = Event.objects.create(
            organizer=other_organizer,
            title="Other Summary Event",
            status=Event.Status.PUBLISHED,
            starts_at=now + timedelta(days=1),
            ends_at=now + timedelta(days=1, hours=2),
        )

        ticket_type = TicketType.objects.create(
            event=event,
            name="General Admission",
            price_cents=2500,
            total_quantity=100,
            sold_quantity=2,
        )

        other_ticket_type = TicketType.objects.create(
            event=other_event,
            name="General Admission",
            price_cents=5000,
            total_quantity=100,
            sold_quantity=1,
        )

        reservation = Reservation.objects.create(
            customer=customer,
            ticket_type=ticket_type,
            quantity=2,
            status=Reservation.Status.CONFIRMED,
            expires_at=now + timedelta(minutes=10),
        )

        other_reservation = Reservation.objects.create(
            customer=customer,
            ticket_type=other_ticket_type,
            quantity=1,
            status=Reservation.Status.CONFIRMED,
            expires_at=now + timedelta(minutes=10),
        )

        payment_attempt = PaymentAttempt.objects.create(
            reservation=reservation,
            idempotency_key="summary-payment-key",
            merchant_reference="summary-payment-reference",
            amount_cents=5000,
            status=PaymentAttempt.Status.SUCCESSFUL,
        )

        other_payment_attempt = PaymentAttempt.objects.create(
            reservation=other_reservation,
            idempotency_key="other-summary-payment-key",
            merchant_reference="other-summary-payment-reference",
            amount_cents=5000,
            status=PaymentAttempt.Status.SUCCESSFUL,
        )

        _create_order_for_successful_payment(
            reservation=reservation,
            payment_attempt=payment_attempt,
        )
        _create_order_for_successful_payment(
            reservation=other_reservation,
            payment_attempt=other_payment_attempt,
        )

        summary = get_organizer_order_summary(
            organizer=organizer,
        )

        self.assertEqual(summary["order_count"], 1)
        self.assertEqual(summary["ticket_count"], 2)
        self.assertEqual(summary["gross_amount_cents"], 5000)
        self.assertEqual(summary["platform_fee_cents"], 500)
        self.assertEqual(summary["organizer_net_cents"], 4500)

    def test_get_organizer_order_summary_filters_by_created_at(self):
        organizer = User.objects.create_user(
            username="summaryfilterorganizer",
            role=User.Role.ORGANIZER,
        )

        customer = User.objects.create_user(
            username="summaryfiltercustomer",
            role=User.Role.CUSTOMER,
        )

        now = timezone.now()

        event = Event.objects.create(
            organizer=organizer,
            title="Summary Filter Event",
            status=Event.Status.PUBLISHED,
            starts_at=now + timedelta(days=1),
            ends_at=now + timedelta(days=1, hours=2),
        )

        ticket_type = TicketType.objects.create(
            event=event,
            name="General Admission",
            price_cents=2500,
            total_quantity=100,
            sold_quantity=2,
        )

        reservation = Reservation.objects.create(
            customer=customer,
            ticket_type=ticket_type,
            quantity=1,
            status=Reservation.Status.CONFIRMED,
            expires_at=now + timedelta(minutes=10),
        )

        old_reservation = Reservation.objects.create(
            customer=customer,
            ticket_type=ticket_type,
            quantity=1,
            status=Reservation.Status.CONFIRMED,
            expires_at=now + timedelta(minutes=10),
        )

        payment_attempt = PaymentAttempt.objects.create(
            reservation=reservation,
            idempotency_key="summary-filter-payment-key",
            merchant_reference="summary-filter-payment-reference",
            amount_cents=2500,
            status=PaymentAttempt.Status.SUCCESSFUL,
        )

        old_payment_attempt = PaymentAttempt.objects.create(
            reservation=old_reservation,
            idempotency_key="summary-filter-old-payment-key",
            merchant_reference="summary-filter-old-payment-reference",
            amount_cents=2500,
            status=PaymentAttempt.Status.SUCCESSFUL,
        )

        _create_order_for_successful_payment(
            reservation=reservation,
            payment_attempt=payment_attempt,
        )
        old_order = _create_order_for_successful_payment(
            reservation=old_reservation,
            payment_attempt=old_payment_attempt,
        )

        old_order.created_at = now - timedelta(days=30)
        old_order.save(update_fields=["created_at"])

        summary = get_organizer_order_summary(
            organizer=organizer,
            created_at_from=now - timedelta(days=1),
        )

        self.assertEqual(summary["order_count"], 1)
        self.assertEqual(summary["ticket_count"], 1)
        self.assertEqual(summary["gross_amount_cents"], 2500)

    def test_get_organizer_order_summary_filters_by_event_id(self):
        organizer = User.objects.create_user(
            username="summaryeventfilterorganizer",
            role=User.Role.ORGANIZER,
        )

        customer = User.objects.create_user(
            username="summaryeventfiltercustomer",
            role=User.Role.CUSTOMER,
        )

        now = timezone.now()

        event = Event.objects.create(
            organizer=organizer,
            title="Filtered Summary Event",
            status=Event.Status.PUBLISHED,
            starts_at=now + timedelta(days=1),
            ends_at=now + timedelta(days=1, hours=2),
        )

        other_event = Event.objects.create(
            organizer=organizer,
            title="Other Filtered Summary Event",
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

        other_ticket_type = TicketType.objects.create(
            event=other_event,
            name="VIP",
            price_cents=5000,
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

        other_reservation = Reservation.objects.create(
            customer=customer,
            ticket_type=other_ticket_type,
            quantity=1,
            status=Reservation.Status.CONFIRMED,
            expires_at=now + timedelta(minutes=10),
        )

        payment_attempt = PaymentAttempt.objects.create(
            reservation=reservation,
            idempotency_key="summary-event-filter-payment-key",
            merchant_reference="summary-event-filter-payment-reference",
            amount_cents=2500,
            status=PaymentAttempt.Status.SUCCESSFUL,
        )

        other_payment_attempt = PaymentAttempt.objects.create(
            reservation=other_reservation,
            idempotency_key="other-summary-event-filter-payment-key",
            merchant_reference="other-summary-event-filter-payment-reference",
            amount_cents=5000,
            status=PaymentAttempt.Status.SUCCESSFUL,
        )

        _create_order_for_successful_payment(
            reservation=reservation,
            payment_attempt=payment_attempt,
        )
        _create_order_for_successful_payment(
            reservation=other_reservation,
            payment_attempt=other_payment_attempt,
        )

        summary = get_organizer_order_summary(
            organizer=organizer,
            event_id=event.id,
        )

        self.assertEqual(summary["order_count"], 1)
        self.assertEqual(summary["ticket_count"], 1)
        self.assertEqual(summary["gross_amount_cents"], 2500)

    def test_get_organizer_order_details_scopes_to_organizer(self):
        organizer = User.objects.create_user(
            username="detailsorganizer",
            role=User.Role.ORGANIZER,
        )

        other_organizer = User.objects.create_user(
            username="detailsotherorganizer",
            role=User.Role.ORGANIZER,
        )

        customer = User.objects.create_user(
            username="detailscustomer",
            role=User.Role.CUSTOMER,
        )

        now = timezone.now()

        event = Event.objects.create(
            organizer=organizer,
            title="Details Event",
            status=Event.Status.PUBLISHED,
            starts_at=now + timedelta(days=1),
            ends_at=now + timedelta(days=1, hours=2),
        )

        other_event = Event.objects.create(
            organizer=other_organizer,
            title="Other Details Event",
            status=Event.Status.PUBLISHED,
            starts_at=now + timedelta(days=1),
            ends_at=now + timedelta(days=1, hours=2),
        )

        ticket_type = TicketType.objects.create(
            event=event,
            name="General Admission",
            price_cents=2500,
            total_quantity=100,
            sold_quantity=2,
        )

        other_ticket_type = TicketType.objects.create(
            event=other_event,
            name="General Admission",
            price_cents=5000,
            total_quantity=100,
            sold_quantity=1,
        )

        reservation = Reservation.objects.create(
            customer=customer,
            ticket_type=ticket_type,
            quantity=2,
            status=Reservation.Status.CONFIRMED,
            expires_at=now + timedelta(minutes=10),
        )

        other_reservation = Reservation.objects.create(
            customer=customer,
            ticket_type=other_ticket_type,
            quantity=1,
            status=Reservation.Status.CONFIRMED,
            expires_at=now + timedelta(minutes=10),
        )

        payment_attempt = PaymentAttempt.objects.create(
            reservation=reservation,
            idempotency_key="details-payment-key",
            merchant_reference="details-payment-reference",
            amount_cents=5000,
            status=PaymentAttempt.Status.SUCCESSFUL,
        )

        other_payment_attempt = PaymentAttempt.objects.create(
            reservation=other_reservation,
            idempotency_key="other-details-payment-key",
            merchant_reference="other-details-payment-reference",
            amount_cents=5000,
            status=PaymentAttempt.Status.SUCCESSFUL,
        )

        order = _create_order_for_successful_payment(
            reservation=reservation,
            payment_attempt=payment_attempt,
        )
        _create_order_for_successful_payment(
            reservation=other_reservation,
            payment_attempt=other_payment_attempt,
        )

        details = get_organizer_order_details(
            organizer=organizer,
        )

        self.assertEqual(len(details), 1)
        self.assertEqual(details[0]["order_id"], order.id)
        self.assertEqual(details[0]["event_title"], "Details Event")
        self.assertEqual(
            details[0]["ticket_type_name"],
            "General Admission",
        )
        self.assertEqual(
            details[0]["customer_username"],
            "detailscustomer",
        )
        self.assertEqual(details[0]["quantity"], 2)
        self.assertEqual(details[0]["ticket_count"], 2)
        self.assertEqual(details[0]["gross_amount_cents"], 5000)
        self.assertEqual(details[0]["platform_fee_cents"], 500)
        self.assertEqual(details[0]["organizer_net_cents"], 4500)
        self.assertEqual(
            details[0]["merchant_reference"],
            "details-payment-reference",
        )


class OrganizerOrderSummaryApiTests(APITestCase):
    def test_organizer_can_view_sales_summary(self):
        organizer = User.objects.create_user(
            username="apisummaryorganizer",
            role=User.Role.ORGANIZER,
        )

        customer = User.objects.create_user(
            username="apisummarycustomer",
            role=User.Role.CUSTOMER,
        )

        now = timezone.now()

        event = Event.objects.create(
            organizer=organizer,
            title="API Summary Event",
            status=Event.Status.PUBLISHED,
            starts_at=now + timedelta(days=1),
            ends_at=now + timedelta(days=1, hours=2),
        )

        ticket_type = TicketType.objects.create(
            event=event,
            name="General Admission",
            price_cents=2500,
            total_quantity=100,
            sold_quantity=2,
        )

        reservation = Reservation.objects.create(
            customer=customer,
            ticket_type=ticket_type,
            quantity=2,
            status=Reservation.Status.CONFIRMED,
            expires_at=now + timedelta(minutes=10),
        )

        payment_attempt = PaymentAttempt.objects.create(
            reservation=reservation,
            idempotency_key="api-summary-payment-key",
            merchant_reference="api-summary-payment-reference",
            amount_cents=5000,
            status=PaymentAttempt.Status.SUCCESSFUL,
        )

        _create_order_for_successful_payment(
            reservation=reservation,
            payment_attempt=payment_attempt,
        )

        self.client.force_authenticate(user=organizer)

        response = self.client.get(
            reverse("organizer_order_summary")
        )

        self.assertEqual(
            response.status_code,
            status.HTTP_200_OK,
        )
        self.assertEqual(response.data["order_count"], 1)
        self.assertEqual(response.data["ticket_count"], 2)
        self.assertEqual(response.data["gross_amount_cents"], 5000)
        self.assertEqual(response.data["platform_fee_cents"], 500)
        self.assertEqual(response.data["organizer_net_cents"], 4500)

    def test_organizer_summary_accepts_created_at_filter(self):
        organizer = User.objects.create_user(
            username="apifiltersummaryorganizer",
            role=User.Role.ORGANIZER,
        )

        customer = User.objects.create_user(
            username="apifiltersummarycustomer",
            role=User.Role.CUSTOMER,
        )

        now = timezone.now()

        event = Event.objects.create(
            organizer=organizer,
            title="API Filter Summary Event",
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

        old_reservation = Reservation.objects.create(
            customer=customer,
            ticket_type=ticket_type,
            quantity=1,
            status=Reservation.Status.CONFIRMED,
            expires_at=now + timedelta(minutes=10),
        )

        payment_attempt = PaymentAttempt.objects.create(
            reservation=reservation,
            idempotency_key="api-filter-summary-payment-key",
            merchant_reference="api-filter-summary-payment-reference",
            amount_cents=2500,
            status=PaymentAttempt.Status.SUCCESSFUL,
        )

        old_payment_attempt = PaymentAttempt.objects.create(
            reservation=old_reservation,
            idempotency_key="api-filter-summary-old-payment-key",
            merchant_reference="api-filter-summary-old-payment-reference",
            amount_cents=2500,
            status=PaymentAttempt.Status.SUCCESSFUL,
        )

        _create_order_for_successful_payment(
            reservation=reservation,
            payment_attempt=payment_attempt,
        )
        old_order = _create_order_for_successful_payment(
            reservation=old_reservation,
            payment_attempt=old_payment_attempt,
        )

        old_order.created_at = now - timedelta(days=30)
        old_order.save(update_fields=["created_at"])

        self.client.force_authenticate(user=organizer)

        response = self.client.get(
            reverse("organizer_order_summary"),
            {
                "created_at_from": (
                    now - timedelta(days=1)
                ).isoformat(),
            },
        )

        self.assertEqual(
            response.status_code,
            status.HTTP_200_OK,
        )
        self.assertEqual(response.data["order_count"], 1)
        self.assertEqual(response.data["ticket_count"], 1)
        self.assertEqual(response.data["gross_amount_cents"], 2500)

    def test_organizer_summary_accepts_event_id_filter(self):
        organizer = User.objects.create_user(
            username="apieventfiltersummaryorganizer",
            role=User.Role.ORGANIZER,
        )

        customer = User.objects.create_user(
            username="apieventfiltersummarycustomer",
            role=User.Role.CUSTOMER,
        )

        now = timezone.now()

        event = Event.objects.create(
            organizer=organizer,
            title="API Event Filter Summary Event",
            status=Event.Status.PUBLISHED,
            starts_at=now + timedelta(days=1),
            ends_at=now + timedelta(days=1, hours=2),
        )

        other_event = Event.objects.create(
            organizer=organizer,
            title="Other API Event Filter Summary Event",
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

        other_ticket_type = TicketType.objects.create(
            event=other_event,
            name="VIP",
            price_cents=5000,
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

        other_reservation = Reservation.objects.create(
            customer=customer,
            ticket_type=other_ticket_type,
            quantity=1,
            status=Reservation.Status.CONFIRMED,
            expires_at=now + timedelta(minutes=10),
        )

        payment_attempt = PaymentAttempt.objects.create(
            reservation=reservation,
            idempotency_key="api-event-filter-summary-payment-key",
            merchant_reference="api-event-filter-summary-payment-reference",
            amount_cents=2500,
            status=PaymentAttempt.Status.SUCCESSFUL,
        )

        other_payment_attempt = PaymentAttempt.objects.create(
            reservation=other_reservation,
            idempotency_key="other-api-event-filter-summary-payment-key",
            merchant_reference=(
                "other-api-event-filter-summary-payment-reference"
            ),
            amount_cents=5000,
            status=PaymentAttempt.Status.SUCCESSFUL,
        )

        _create_order_for_successful_payment(
            reservation=reservation,
            payment_attempt=payment_attempt,
        )
        _create_order_for_successful_payment(
            reservation=other_reservation,
            payment_attempt=other_payment_attempt,
        )

        self.client.force_authenticate(user=organizer)

        response = self.client.get(
            reverse("organizer_order_summary"),
            {
                "event_id": event.id,
            },
        )

        self.assertEqual(
            response.status_code,
            status.HTTP_200_OK,
        )
        self.assertEqual(response.data["order_count"], 1)
        self.assertEqual(response.data["ticket_count"], 1)
        self.assertEqual(response.data["gross_amount_cents"], 2500)


class OrganizerOrderDetailsApiTests(APITestCase):
    def test_organizer_can_view_order_details(self):
        organizer = User.objects.create_user(
            username="apidetailsorganizer",
            role=User.Role.ORGANIZER,
        )

        customer = User.objects.create_user(
            username="apidetailscustomer",
            role=User.Role.CUSTOMER,
        )

        now = timezone.now()

        event = Event.objects.create(
            organizer=organizer,
            title="API Details Event",
            status=Event.Status.PUBLISHED,
            starts_at=now + timedelta(days=1),
            ends_at=now + timedelta(days=1, hours=2),
        )

        ticket_type = TicketType.objects.create(
            event=event,
            name="General Admission",
            price_cents=2500,
            total_quantity=100,
            sold_quantity=2,
        )

        reservation = Reservation.objects.create(
            customer=customer,
            ticket_type=ticket_type,
            quantity=2,
            status=Reservation.Status.CONFIRMED,
            expires_at=now + timedelta(minutes=10),
        )

        payment_attempt = PaymentAttempt.objects.create(
            reservation=reservation,
            idempotency_key="api-details-payment-key",
            merchant_reference="api-details-payment-reference",
            amount_cents=5000,
            status=PaymentAttempt.Status.SUCCESSFUL,
        )

        order = _create_order_for_successful_payment(
            reservation=reservation,
            payment_attempt=payment_attempt,
        )

        self.client.force_authenticate(user=organizer)

        response = self.client.get(
            reverse("organizer_order_details")
        )

        self.assertEqual(
            response.status_code,
            status.HTTP_200_OK,
        )
        self.assertEqual(len(response.data["results"]), 1)
        self.assertEqual(
            response.data["results"][0]["order_id"],
            order.id,
        )
        self.assertEqual(
            response.data["results"][0]["event_title"],
            "API Details Event",
        )
        self.assertEqual(
            response.data["results"][0]["ticket_count"],
            2,
        )
        self.assertEqual(
            response.data["results"][0]["organizer_net_cents"],
            4500,
        )


class OrganizerOrderDetailsCsvApiTests(APITestCase):
    def test_organizer_can_export_order_details_csv(self):
        organizer = User.objects.create_user(
            username="apicsvorganizer",
            role=User.Role.ORGANIZER,
        )

        customer = User.objects.create_user(
            username="apicsvcustomer",
            role=User.Role.CUSTOMER,
        )

        now = timezone.now()

        event = Event.objects.create(
            organizer=organizer,
            title="API CSV Event",
            status=Event.Status.PUBLISHED,
            starts_at=now + timedelta(days=1),
            ends_at=now + timedelta(days=1, hours=2),
        )

        ticket_type = TicketType.objects.create(
            event=event,
            name="General Admission",
            price_cents=2500,
            total_quantity=100,
            sold_quantity=2,
        )

        reservation = Reservation.objects.create(
            customer=customer,
            ticket_type=ticket_type,
            quantity=2,
            status=Reservation.Status.CONFIRMED,
            expires_at=now + timedelta(minutes=10),
        )

        payment_attempt = PaymentAttempt.objects.create(
            reservation=reservation,
            idempotency_key="api-csv-payment-key",
            merchant_reference="api-csv-payment-reference",
            amount_cents=5000,
            status=PaymentAttempt.Status.SUCCESSFUL,
        )

        _create_order_for_successful_payment(
            reservation=reservation,
            payment_attempt=payment_attempt,
        )

        self.client.force_authenticate(user=organizer)

        response = self.client.get(
            reverse("organizer_order_details_csv")
        )

        content = response.content.decode()

        self.assertEqual(
            response.status_code,
            status.HTTP_200_OK,
        )
        self.assertEqual(
            response["Content-Type"],
            "text/csv",
        )
        self.assertIn("order_id,order_status,created_at", content)
        self.assertIn("API CSV Event", content)
        self.assertIn("General Admission", content)
        self.assertIn("apicsvcustomer", content)
        self.assertIn("api-csv-payment-reference", content)


class OrganizerOrderDetailsPdfApiTests(APITestCase):
    def test_organizer_can_export_order_details_pdf(self):
        organizer = User.objects.create_user(
            username="apipdforganizer",
            role=User.Role.ORGANIZER,
        )

        customer = User.objects.create_user(
            username="apipdfcustomer",
            role=User.Role.CUSTOMER,
        )

        now = timezone.now()

        event = Event.objects.create(
            organizer=organizer,
            title="API PDF Event",
            status=Event.Status.PUBLISHED,
            starts_at=now + timedelta(days=1),
            ends_at=now + timedelta(days=1, hours=2),
        )

        ticket_type = TicketType.objects.create(
            event=event,
            name="General Admission",
            price_cents=2500,
            total_quantity=100,
            sold_quantity=2,
        )

        reservation = Reservation.objects.create(
            customer=customer,
            ticket_type=ticket_type,
            quantity=2,
            status=Reservation.Status.CONFIRMED,
            expires_at=now + timedelta(minutes=10),
        )

        payment_attempt = PaymentAttempt.objects.create(
            reservation=reservation,
            idempotency_key="api-pdf-payment-key",
            merchant_reference="api-pdf-payment-reference",
            amount_cents=5000,
            status=PaymentAttempt.Status.SUCCESSFUL,
        )

        _create_order_for_successful_payment(
            reservation=reservation,
            payment_attempt=payment_attempt,
        )

        self.client.force_authenticate(user=organizer)

        response = self.client.get(
            reverse("organizer_order_details_pdf")
        )

        self.assertEqual(
            response.status_code,
            status.HTTP_200_OK,
        )
        self.assertEqual(
            response["Content-Type"],
            "application/pdf",
        )
        self.assertTrue(response.content.startswith(b"%PDF"))
