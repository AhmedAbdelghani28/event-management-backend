import hashlib
import hmac as hmac_lib
from datetime import timedelta
from unittest.mock import Mock, patch
from .services import _validate_payment_customer
from django.contrib.auth import get_user_model
from django.db import IntegrityError, transaction
from django.test import TestCase, override_settings
from django.urls import reverse
from django.utils import timezone
from django.core.exceptions import ValidationError
from rest_framework import status
from rest_framework.test import APITestCase
from apps.events.models import Event, TicketType
from apps.audit.models import AuditLog
from apps.reservations.models import Reservation
from apps.orders.models import Order, Ticket
from apps.reconciliation.models import Reconciliation
from .models import PaymentAttempt
from .providers.paymob import (
    PaymobClient,
    PaymobClientError,
    PaymobPaymentIntention,
    build_unified_checkout_url,
    compute_transaction_hmac,
)

from .services import (
    _calculate_payment_amount,
    _generate_merchant_reference,
    _get_existing_idempotent_payment_attempt,
    _validate_idempotency_key,
    _validate_payment_customer,
    _validate_payment_reservation_not_expired,
    _validate_payment_reservation_status,
    mark_payment_attempt_failed,
    start_payment_attempt,
    _validate_payment_attempt_can_succeed,
    _confirm_reservation_inventory,
    _mark_payment_attempt_successful,
    finalize_successful_payment,
    simulate_successful_paymob_payment,
    _mark_payment_compensation_required,
    _payment_success_requires_compensation,
    _expire_reservation_for_late_payment_success,
    build_paymob_payment_intention_data,
    create_paymob_payment_intention,
    process_paymob_transaction_webhook,
)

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

    def test_reservation_cannot_have_two_pending_payment_attempts(self):
        organizer = User.objects.create_user(
            username="pendingpaymentorganizer",
            role=User.Role.ORGANIZER,
        )

        customer = User.objects.create_user(
            username="pendingpaymentcustomer",
            role=User.Role.CUSTOMER,
        )

        now = timezone.now()

        event = Event.objects.create(
            organizer=organizer,
            title="Pending Payment Test",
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

        PaymentAttempt.objects.create(
            reservation=reservation,
            idempotency_key="pending-payment-key-1",
            merchant_reference="pending-payment-reference-1",
            amount_cents=2500,
            status=PaymentAttempt.Status.PENDING,
        )

        with self.assertRaises(IntegrityError):
            with transaction.atomic():
                PaymentAttempt.objects.create(
                    reservation=reservation,
                    idempotency_key="pending-payment-key-2",
                    merchant_reference="pending-payment-reference-2",
                    amount_cents=2500,
                    status=PaymentAttempt.Status.PENDING,
                )

    def test_failed_attempt_does_not_block_new_pending_attempt(self):
        organizer = User.objects.create_user(
            username="failedpendingorganizer",
            role=User.Role.ORGANIZER,
        )

        customer = User.objects.create_user(
            username="failedpendingcustomer",
            role=User.Role.CUSTOMER,
        )

        now = timezone.now()

        event = Event.objects.create(
            organizer=organizer,
            title="Failed Then Pending Payment Test",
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

        PaymentAttempt.objects.create(
            reservation=reservation,
            idempotency_key="failed-payment-key",
            merchant_reference="failed-payment-reference",
            amount_cents=2500,
            status=PaymentAttempt.Status.FAILED,
        )

        pending_attempt = PaymentAttempt.objects.create(
            reservation=reservation,
            idempotency_key="new-pending-payment-key",
            merchant_reference="new-pending-payment-reference",
            amount_cents=2500,
            status=PaymentAttempt.Status.PENDING,
        )

        self.assertEqual(
            pending_attempt.status,
            PaymentAttempt.Status.PENDING,
        )

    def test_payment_idempotency_key_must_be_unique(self):
        organizer = User.objects.create_user(
            username="idempotencyorganizer",
            role=User.Role.ORGANIZER,
        )

        customer = User.objects.create_user(
            username="idempotencycustomer",
            role=User.Role.CUSTOMER,
        )

        now = timezone.now()

        event = Event.objects.create(
            organizer=organizer,
            title="Idempotency Key Test",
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

        PaymentAttempt.objects.create(
            reservation=reservation,
            idempotency_key="same-idempotency-key",
            merchant_reference="idempotency-reference-1",
            amount_cents=2500,
            status=PaymentAttempt.Status.FAILED,
        )

        with self.assertRaises(IntegrityError):
            with transaction.atomic():
                PaymentAttempt.objects.create(
                    reservation=reservation,
                    idempotency_key="same-idempotency-key",
                    merchant_reference="idempotency-reference-2",
                    amount_cents=2500,
                    status=PaymentAttempt.Status.FAILED,
                )

    def test_payment_merchant_reference_must_be_unique(self):
        organizer = User.objects.create_user(
            username="merchantreferenceorganizer",
            role=User.Role.ORGANIZER,
        )

        customer = User.objects.create_user(
            username="merchantreferencecustomer",
            role=User.Role.CUSTOMER,
        )

        now = timezone.now()

        event = Event.objects.create(
            organizer=organizer,
            title="Merchant Reference Test",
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

        PaymentAttempt.objects.create(
            reservation=reservation,
            idempotency_key="merchant-reference-key-1",
            merchant_reference="same-merchant-reference",
            amount_cents=2500,
            status=PaymentAttempt.Status.FAILED,
        )

        with self.assertRaises(IntegrityError):
            with transaction.atomic():
                PaymentAttempt.objects.create(
                    reservation=reservation,
                    idempotency_key="merchant-reference-key-2",
                    merchant_reference="same-merchant-reference",
                    amount_cents=2500,
                    status=PaymentAttempt.Status.FAILED,
                )

    def test_paymob_transaction_id_must_be_unique_when_present(self):
        organizer = User.objects.create_user(
            username="paymobtransactionorganizer",
            role=User.Role.ORGANIZER,
        )

        customer = User.objects.create_user(
            username="paymobtransactioncustomer",
            role=User.Role.CUSTOMER,
        )

        now = timezone.now()

        event = Event.objects.create(
            organizer=organizer,
            title="Paymob Transaction ID Test",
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

        PaymentAttempt.objects.create(
            reservation=reservation,
            idempotency_key="paymob-transaction-key-1",
            merchant_reference="paymob-transaction-reference-1",
            amount_cents=2500,
            status=PaymentAttempt.Status.FAILED,
            paymob_transaction_id="paymob-txn-123",
        )

        with self.assertRaises(IntegrityError):
            with transaction.atomic():
                PaymentAttempt.objects.create(
                    reservation=reservation,
                    idempotency_key="paymob-transaction-key-2",
                    merchant_reference="paymob-transaction-reference-2",
                    amount_cents=2500,
                    status=PaymentAttempt.Status.FAILED,
                    paymob_transaction_id="paymob-txn-123",
                )


class PaymentServiceTests(TestCase):
    def test_organizer_cannot_start_payment(self):
        organizer = User.objects.create_user(
            username="paymentserviceorganizer",
            role=User.Role.ORGANIZER,
        )

        customer = User.objects.create_user(
            username="paymentservicecustomer",
            role=User.Role.CUSTOMER,
        )

        now = timezone.now()

        event = Event.objects.create(
            organizer=organizer,
            title="Payment Service Role Test",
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

        with self.assertRaises(ValidationError):
            _validate_payment_customer(
                reservation=reservation,
                customer=organizer,
            )

    def test_customer_cannot_start_payment_for_another_customers_reservation(self):
        organizer = User.objects.create_user(
            username="paymentownershiporganizer",
            role=User.Role.ORGANIZER,
        )

        owner = User.objects.create_user(
            username="paymentowner",
            role=User.Role.CUSTOMER,
        )

        other_customer = User.objects.create_user(
            username="paymentothercustomer",
            role=User.Role.CUSTOMER,
        )

        now = timezone.now()

        event = Event.objects.create(
            organizer=organizer,
            title="Payment Ownership Test",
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
            customer=owner,
            ticket_type=ticket_type,
            quantity=1,
            status=Reservation.Status.ACTIVE,
            expires_at=now + timedelta(minutes=10),
        )

        with self.assertRaises(ValidationError):
            _validate_payment_customer(
                reservation=reservation,
                customer=other_customer,
            )

    def test_cancelled_reservation_cannot_start_payment(self):
        organizer = User.objects.create_user(
            username="cancelledpaymentorganizer",
            role=User.Role.ORGANIZER,
        )

        customer = User.objects.create_user(
            username="cancelledpaymentcustomer",
            role=User.Role.CUSTOMER,
        )

        now = timezone.now()

        event = Event.objects.create(
            organizer=organizer,
            title="Cancelled Payment Test",
            status=Event.Status.PUBLISHED,
            starts_at=now + timedelta(days=1),
            ends_at=now + timedelta(days=1, hours=2),
        )

        ticket_type = TicketType.objects.create(
            event=event,
            name="General Admission",
            price_cents=2500,
            total_quantity=100,
        )

        reservation = Reservation.objects.create(
            customer=customer,
            ticket_type=ticket_type,
            quantity=1,
            status=Reservation.Status.CANCELLED,
            expires_at=now + timedelta(minutes=10),
        )

        with self.assertRaises(ValidationError):
            _validate_payment_reservation_status(
                reservation=reservation,
            )

    def test_active_but_expired_reservation_cannot_start_payment(self):
        organizer = User.objects.create_user(
            username="expiredpaymentorganizer",
            role=User.Role.ORGANIZER,
        )

        customer = User.objects.create_user(
            username="expiredpaymentcustomer",
            role=User.Role.CUSTOMER,
        )

        now = timezone.now()

        event = Event.objects.create(
            organizer=organizer,
            title="Expired Payment Test",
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
            expires_at=now - timedelta(minutes=1),
        )

        with self.assertRaises(ValidationError):
            _validate_payment_reservation_not_expired(
                reservation=reservation,
            )

    def test_payment_amount_is_calculated_from_reservation(self):
        organizer = User.objects.create_user(
            username="paymentamountserviceorganizer",
            role=User.Role.ORGANIZER,
        )

        customer = User.objects.create_user(
            username="paymentamountservicecustomer",
            role=User.Role.CUSTOMER,
        )

        now = timezone.now()

        event = Event.objects.create(
            organizer=organizer,
            title="Payment Amount Service Test",
            status=Event.Status.PUBLISHED,
            starts_at=now + timedelta(days=1),
            ends_at=now + timedelta(days=1, hours=2),
        )

        ticket_type = TicketType.objects.create(
            event=event,
            name="General Admission",
            price_cents=2500,
            total_quantity=100,
            held_quantity=3,
        )

        reservation = Reservation.objects.create(
            customer=customer,
            ticket_type=ticket_type,
            quantity=3,
            status=Reservation.Status.ACTIVE,
            expires_at=now + timedelta(minutes=10),
        )

        amount_cents = _calculate_payment_amount(
            reservation=reservation,
        )

        self.assertEqual(amount_cents, 7500)

    def test_empty_idempotency_key_is_rejected(self):
        with self.assertRaises(ValidationError):
            _validate_idempotency_key(
                idempotency_key="",
            )

    def test_whitespace_idempotency_key_is_rejected(self):
        with self.assertRaises(ValidationError):
            _validate_idempotency_key(
                idempotency_key="   ",
            )

    def test_same_idempotency_key_and_same_request_returns_existing_attempt(self):
        organizer = User.objects.create_user(
            username="sameidempotencyorganizer",
            role=User.Role.ORGANIZER,
        )

        customer = User.objects.create_user(
            username="sameidempotencycustomer",
            role=User.Role.CUSTOMER,
        )

        now = timezone.now()

        event = Event.objects.create(
            organizer=organizer,
            title="Same Idempotency Request Test",
            status=Event.Status.PUBLISHED,
            starts_at=now + timedelta(days=1),
            ends_at=now + timedelta(days=1, hours=2),
        )

        ticket_type = TicketType.objects.create(
            event=event,
            name="General Admission",
            price_cents=2500,
            total_quantity=100,
            held_quantity=2,
        )

        reservation = Reservation.objects.create(
            customer=customer,
            ticket_type=ticket_type,
            quantity=2,
            status=Reservation.Status.ACTIVE,
            expires_at=now + timedelta(minutes=10),
        )

        existing_attempt = PaymentAttempt.objects.create(
            reservation=reservation,
            idempotency_key="same-request-key",
            merchant_reference="same-request-reference",
            amount_cents=5000,
            status=PaymentAttempt.Status.FAILED,
        )

        result = _get_existing_idempotent_payment_attempt(
            reservation=reservation,
            idempotency_key="same-request-key",
            amount_cents=5000,
        )

        self.assertEqual(result.id, existing_attempt.id)

    def test_same_idempotency_key_with_different_amount_is_rejected(self):
        organizer = User.objects.create_user(
            username="differentamountorganizer",
            role=User.Role.ORGANIZER,
        )

        customer = User.objects.create_user(
            username="differentamountcustomer",
            role=User.Role.CUSTOMER,
        )

        now = timezone.now()

        event = Event.objects.create(
            organizer=organizer,
            title="Different Idempotency Amount Test",
            status=Event.Status.PUBLISHED,
            starts_at=now + timedelta(days=1),
            ends_at=now + timedelta(days=1, hours=2),
        )

        ticket_type = TicketType.objects.create(
            event=event,
            name="General Admission",
            price_cents=2500,
            total_quantity=100,
            held_quantity=2,
        )

        reservation = Reservation.objects.create(
            customer=customer,
            ticket_type=ticket_type,
            quantity=2,
            status=Reservation.Status.ACTIVE,
            expires_at=now + timedelta(minutes=10),
        )

        PaymentAttempt.objects.create(
            reservation=reservation,
            idempotency_key="different-amount-key",
            merchant_reference="different-amount-reference",
            amount_cents=5000,
            status=PaymentAttempt.Status.FAILED,
        )

        with self.assertRaises(ValidationError):
            _get_existing_idempotent_payment_attempt(
                reservation=reservation,
                idempotency_key="different-amount-key",
                amount_cents=7500,
            )

    def test_same_idempotency_key_with_different_reservation_is_rejected(self):
        organizer = User.objects.create_user(
            username="differentreservationorganizer",
            role=User.Role.ORGANIZER,
        )

        customer = User.objects.create_user(
            username="differentreservationcustomer",
            role=User.Role.CUSTOMER,
        )

        now = timezone.now()

        event = Event.objects.create(
            organizer=organizer,
            title="Different Idempotency Reservation Test",
            status=Event.Status.PUBLISHED,
            starts_at=now + timedelta(days=1),
            ends_at=now + timedelta(days=1, hours=2),
        )

        ticket_type = TicketType.objects.create(
            event=event,
            name="General Admission",
            price_cents=2500,
            total_quantity=100,
            held_quantity=2,
        )

        first_reservation = Reservation.objects.create(
            customer=customer,
            ticket_type=ticket_type,
            quantity=1,
            status=Reservation.Status.ACTIVE,
            expires_at=now + timedelta(minutes=10),
        )

        second_reservation = Reservation.objects.create(
            customer=customer,
            ticket_type=ticket_type,
            quantity=1,
            status=Reservation.Status.ACTIVE,
            expires_at=now + timedelta(minutes=10),
        )

        PaymentAttempt.objects.create(
            reservation=first_reservation,
            idempotency_key="different-reservation-key",
            merchant_reference="different-reservation-reference",
            amount_cents=2500,
            status=PaymentAttempt.Status.FAILED,
        )

        with self.assertRaises(ValidationError):
            _get_existing_idempotent_payment_attempt(
                reservation=second_reservation,
                idempotency_key="different-reservation-key",
                amount_cents=2500,
            )

    def test_generate_merchant_reference(self):
        first_reference = _generate_merchant_reference()
        second_reference = _generate_merchant_reference()

        self.assertTrue(first_reference.startswith("pay_"))
        self.assertTrue(second_reference.startswith("pay_"))
        self.assertNotEqual(first_reference, second_reference)

    def test_start_payment_attempt_creates_pending_attempt(self):
        organizer = User.objects.create_user(
            username="startpaymentorganizer",
            role=User.Role.ORGANIZER,
        )

        customer = User.objects.create_user(
            username="startpaymentcustomer",
            role=User.Role.CUSTOMER,
        )

        now = timezone.now()

        event = Event.objects.create(
            organizer=organizer,
            title="Start Payment Test",
            status=Event.Status.PUBLISHED,
            starts_at=now + timedelta(days=1),
            ends_at=now + timedelta(days=1, hours=2),
        )

        ticket_type = TicketType.objects.create(
            event=event,
            name="General Admission",
            price_cents=2500,
            total_quantity=100,
            held_quantity=2,
        )

        reservation = Reservation.objects.create(
            customer=customer,
            ticket_type=ticket_type,
            quantity=2,
            status=Reservation.Status.ACTIVE,
            expires_at=now + timedelta(minutes=10),
        )

        payment_attempt = start_payment_attempt(
            reservation=reservation,
            customer=customer,
            idempotency_key="start-payment-key",
        )

        self.assertEqual(
            payment_attempt.status,
            PaymentAttempt.Status.PENDING,
        )

        self.assertEqual(
            payment_attempt.reservation_id,
            reservation.id,
        )

        self.assertEqual(
            payment_attempt.amount_cents,
            5000,
        )

        self.assertEqual(
            payment_attempt.idempotency_key,
            "start-payment-key",
        )

        self.assertTrue(
            payment_attempt.merchant_reference.startswith("pay_")
        )
        self.assertTrue(
            AuditLog.objects.filter(
                actor=customer,
                action="payment.attempt.started",
                target_type="payments.PaymentAttempt",
                target_id=str(payment_attempt.id),
                metadata__reservation_id=reservation.id,
                metadata__amount_cents=5000,
            ).exists()
        )

    def test_start_payment_attempt_with_same_idempotency_key_returns_existing_attempt(self):
        organizer = User.objects.create_user(
            username="startidempotencyorganizer",
            role=User.Role.ORGANIZER,
        )

        customer = User.objects.create_user(
            username="startidempotencycustomer",
            role=User.Role.CUSTOMER,
        )

        now = timezone.now()

        event = Event.objects.create(
            organizer=organizer,
            title="Start Payment Idempotency Test",
            status=Event.Status.PUBLISHED,
            starts_at=now + timedelta(days=1),
            ends_at=now + timedelta(days=1, hours=2),
        )

        ticket_type = TicketType.objects.create(
            event=event,
            name="General Admission",
            price_cents=2500,
            total_quantity=100,
            held_quantity=2,
        )

        reservation = Reservation.objects.create(
            customer=customer,
            ticket_type=ticket_type,
            quantity=2,
            status=Reservation.Status.ACTIVE,
            expires_at=now + timedelta(minutes=10),
        )

        first_attempt = start_payment_attempt(
            reservation=reservation,
            customer=customer,
            idempotency_key="repeated-start-payment-key",
        )

        second_attempt = start_payment_attempt(
            reservation=reservation,
            customer=customer,
            idempotency_key="repeated-start-payment-key",
        )

        self.assertEqual(
            first_attempt.id,
            second_attempt.id,
        )

        self.assertEqual(
            PaymentAttempt.objects.filter(
                reservation=reservation,
            ).count(),
            1,
        )

    def test_start_payment_attempt_rejects_second_pending_attempt(self):
        organizer = User.objects.create_user(
            username="secondpendingorganizer",
            role=User.Role.ORGANIZER,
        )

        customer = User.objects.create_user(
            username="secondpendingcustomer",
            role=User.Role.CUSTOMER,
        )

        now = timezone.now()

        event = Event.objects.create(
            organizer=organizer,
            title="Second Pending Payment Test",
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

        start_payment_attempt(
            reservation=reservation,
            customer=customer,
            idempotency_key="first-pending-key",
        )

        with self.assertRaises(ValidationError):
            start_payment_attempt(
                reservation=reservation,
                customer=customer,
                idempotency_key="second-pending-key",
            )

        self.assertEqual(
            PaymentAttempt.objects.filter(
                reservation=reservation,
            ).count(),
            1,
        )

    def test_start_payment_attempt_allows_retry_after_failed_attempt(self):
        organizer = User.objects.create_user(
            username="retryfailedorganizer",
            role=User.Role.ORGANIZER,
        )

        customer = User.objects.create_user(
            username="retryfailedcustomer",
            role=User.Role.CUSTOMER,
        )

        now = timezone.now()

        event = Event.objects.create(
            organizer=organizer,
            title="Retry Failed Payment Test",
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

        PaymentAttempt.objects.create(
            reservation=reservation,
            idempotency_key="failed-attempt-key",
            merchant_reference="failed-attempt-reference",
            amount_cents=2500,
            status=PaymentAttempt.Status.FAILED,
        )

        new_attempt = start_payment_attempt(
            reservation=reservation,
            customer=customer,
            idempotency_key="retry-attempt-key",
        )

        self.assertEqual(
            new_attempt.status,
            PaymentAttempt.Status.PENDING,
        )

        self.assertEqual(
            PaymentAttempt.objects.filter(
                reservation=reservation,
            ).count(),
            2,
        )

    def test_pending_payment_attempt_can_be_marked_failed(self):
        organizer = User.objects.create_user(
            username="markfailedorganizer",
            role=User.Role.ORGANIZER,
        )

        customer = User.objects.create_user(
            username="markfailedcustomer",
            role=User.Role.CUSTOMER,
        )

        now = timezone.now()

        event = Event.objects.create(
            organizer=organizer,
            title="Mark Payment Failed Test",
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
            idempotency_key="mark-failed-key",
            merchant_reference="mark-failed-reference",
            amount_cents=2500,
            status=PaymentAttempt.Status.PENDING,
        )

        failed_attempt = mark_payment_attempt_failed(
            payment_attempt=payment_attempt,
        )

        self.assertEqual(
            failed_attempt.status,
            PaymentAttempt.Status.FAILED,
        )

        payment_attempt.refresh_from_db()

        self.assertEqual(
            payment_attempt.status,
            PaymentAttempt.Status.FAILED,
        )

    def test_mark_payment_attempt_failed_is_idempotent(self):
        organizer = User.objects.create_user(
            username="markfailedidempotentorganizer",
            role=User.Role.ORGANIZER,
        )

        customer = User.objects.create_user(
            username="markfailedidempotentcustomer",
            role=User.Role.CUSTOMER,
        )

        now = timezone.now()

        event = Event.objects.create(
            organizer=organizer,
            title="Idempotent Failed Payment Test",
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
            idempotency_key="mark-failed-idempotent-key",
            merchant_reference="mark-failed-idempotent-reference",
            amount_cents=2500,
            status=PaymentAttempt.Status.FAILED,
        )

        result = mark_payment_attempt_failed(
            payment_attempt=payment_attempt,
        )

        self.assertEqual(
            result.status,
            PaymentAttempt.Status.FAILED,
        )

        self.assertEqual(
            result.id,
            payment_attempt.id,
        )

    def test_pending_payment_attempt_can_succeed(self):
        payment_attempt = PaymentAttempt(
            status=PaymentAttempt.Status.PENDING,
        )

        _validate_payment_attempt_can_succeed(
            payment_attempt
        )

    def test_failed_payment_attempt_cannot_succeed(self):
        payment_attempt = PaymentAttempt(
            status=PaymentAttempt.Status.FAILED,
        )

        with self.assertRaises(ValidationError):
            _validate_payment_attempt_can_succeed(
                payment_attempt
            )

    def test_successful_payment_attempt_cannot_succeed_again(self):
        payment_attempt = PaymentAttempt(
            status=PaymentAttempt.Status.SUCCESSFUL,
        )

        with self.assertRaises(ValidationError):
            _validate_payment_attempt_can_succeed(
                payment_attempt
            )

    def test_confirm_reservation_inventory_moves_held_to_sold(self):
        organizer = User.objects.create_user(
            username="inventoryorganizer",
            role=User.Role.ORGANIZER,
        )

        customer = User.objects.create_user(
            username="inventorycustomer",
            role=User.Role.CUSTOMER,
        )

        now = timezone.now()

        event = Event.objects.create(
            organizer=organizer,
            title="Inventory Confirmation Test",
            status=Event.Status.PUBLISHED,
            starts_at=now + timedelta(days=1),
            ends_at=now + timedelta(days=1, hours=2),
        )

        ticket_type = TicketType.objects.create(
            event=event,
            name="General Admission",
            price_cents=2500,
            total_quantity=10,
            held_quantity=3,
            sold_quantity=2,
        )

        reservation = Reservation.objects.create(
            customer=customer,
            ticket_type=ticket_type,
            quantity=3,
            status=Reservation.Status.ACTIVE,
            expires_at=now + timedelta(minutes=10),
        )

        _confirm_reservation_inventory(
            reservation=reservation,
            ticket_type=ticket_type,
        )

        ticket_type.refresh_from_db()
        reservation.refresh_from_db()

        self.assertEqual(
            ticket_type.held_quantity,
            0,
        )

        self.assertEqual(
            ticket_type.sold_quantity,
            5,
        )

        self.assertEqual(
            reservation.status,
            Reservation.Status.CONFIRMED,
        )

    def test_confirm_reservation_inventory_rejects_insufficient_held_quantity(self):
        organizer = User.objects.create_user(
            username="insufficientheldorganizer",
            role=User.Role.ORGANIZER,
        )

        customer = User.objects.create_user(
            username="insufficientheldcustomer",
            role=User.Role.CUSTOMER,
        )

        now = timezone.now()

        event = Event.objects.create(
            organizer=organizer,
            title="Insufficient Held Inventory Test",
            status=Event.Status.PUBLISHED,
            starts_at=now + timedelta(days=1),
            ends_at=now + timedelta(days=1, hours=2),
        )

        ticket_type = TicketType.objects.create(
            event=event,
            name="General Admission",
            price_cents=2500,
            total_quantity=10,
            held_quantity=1,
            sold_quantity=2,
        )

        reservation = Reservation.objects.create(
            customer=customer,
            ticket_type=ticket_type,
            quantity=3,
            status=Reservation.Status.ACTIVE,
            expires_at=now + timedelta(minutes=10),
        )

        with self.assertRaises(ValidationError):
            _confirm_reservation_inventory(
                reservation=reservation,
                ticket_type=ticket_type,
            )

        ticket_type.refresh_from_db()
        reservation.refresh_from_db()

        self.assertEqual(ticket_type.held_quantity, 1)
        self.assertEqual(ticket_type.sold_quantity, 2)
        self.assertEqual(
            reservation.status,
            Reservation.Status.ACTIVE,
        )

    def test_mark_payment_attempt_successful_updates_status_and_provider_fields(self):
        organizer = User.objects.create_user(
            username="successmarkorganizer",
            role=User.Role.ORGANIZER,
        )

        customer = User.objects.create_user(
            username="successmarkcustomer",
            role=User.Role.CUSTOMER,
        )

        now = timezone.now()

        event = Event.objects.create(
            organizer=organizer,
            title="Successful Payment Mark Test",
            status=Event.Status.PUBLISHED,
            starts_at=now + timedelta(days=1),
            ends_at=now + timedelta(days=1, hours=2),
        )

        ticket_type = TicketType.objects.create(
            event=event,
            name="General Admission",
            price_cents=2500,
            total_quantity=10,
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
            idempotency_key="mark-success-key",
            merchant_reference="mark-success-reference",
            amount_cents=2500,
            status=PaymentAttempt.Status.PENDING,
        )

        _mark_payment_attempt_successful(
            payment_attempt=payment_attempt,
            paymob_transaction_id="paymob-tx-123",
            provider_reference="provider-ref-123",
        )

        payment_attempt.refresh_from_db()

        self.assertEqual(
            payment_attempt.status,
            PaymentAttempt.Status.SUCCESSFUL,
        )

        self.assertEqual(
            payment_attempt.paymob_transaction_id,
            "paymob-tx-123",
        )

        self.assertEqual(
            payment_attempt.provider_reference,
            "provider-ref-123",
        )

    def test_finalize_successful_payment_confirms_purchase(self):
        organizer = User.objects.create_user(
            username="finalizeorganizer",
            role=User.Role.ORGANIZER,
        )

        customer = User.objects.create_user(
            username="finalizecustomer",
            role=User.Role.CUSTOMER,
        )

        now = timezone.now()

        event = Event.objects.create(
            organizer=organizer,
            title="Successful Finalization Test",
            status=Event.Status.PUBLISHED,
            starts_at=now + timedelta(days=1),
            ends_at=now + timedelta(days=1, hours=2),
        )

        ticket_type = TicketType.objects.create(
            event=event,
            name="General Admission",
            price_cents=2500,
            total_quantity=10,
            held_quantity=2,
            sold_quantity=1,
        )

        reservation = Reservation.objects.create(
            customer=customer,
            ticket_type=ticket_type,
            quantity=2,
            status=Reservation.Status.ACTIVE,
            expires_at=now + timedelta(minutes=10),
        )

        payment_attempt = PaymentAttempt.objects.create(
            reservation=reservation,
            idempotency_key="finalize-success-key",
            merchant_reference="finalize-success-reference",
            amount_cents=5000,
            status=PaymentAttempt.Status.PENDING,
        )

        order = finalize_successful_payment(
            payment_attempt=payment_attempt,
            paymob_transaction_id="paymob-finalize-tx-123",
            provider_reference="provider-finalize-ref-123",
        )

        payment_attempt.refresh_from_db()
        reservation.refresh_from_db()
        ticket_type.refresh_from_db()
        order.refresh_from_db()

        self.assertEqual(
            payment_attempt.status,
            PaymentAttempt.Status.SUCCESSFUL,
        )

        self.assertEqual(
            reservation.status,
            Reservation.Status.CONFIRMED,
        )

        self.assertEqual(ticket_type.held_quantity, 0)
        self.assertEqual(ticket_type.sold_quantity, 3)

        self.assertEqual(
            order.status,
            Order.Status.CONFIRMED,
        )

        self.assertEqual(
            order.gross_amount_cents,
            5000,
        )

        self.assertEqual(
            Ticket.objects.filter(order=order).count(),
            2,
        )

        self.assertTrue(
            Reconciliation.objects.filter(
                order=order,
                status=Reconciliation.Status.NOT_RECONCILED,
            ).exists()
        )

    @override_settings(PAYMOB_SIMULATION_MODE=True)
    def test_simulate_successful_paymob_payment_confirms_purchase(self):
        organizer = User.objects.create_user(
            username="simulatesuccessorganizer",
            role=User.Role.ORGANIZER,
        )

        customer = User.objects.create_user(
            username="simulatesuccesscustomer",
            role=User.Role.CUSTOMER,
        )

        now = timezone.now()

        event = Event.objects.create(
            organizer=organizer,
            title="Simulated Success Event",
            status=Event.Status.PUBLISHED,
            starts_at=now + timedelta(days=1),
            ends_at=now + timedelta(days=1, hours=2),
        )

        ticket_type = TicketType.objects.create(
            event=event,
            name="General Admission",
            price_cents=2500,
            total_quantity=10,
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
            idempotency_key="simulate-success-key",
            merchant_reference="simulate-success-reference",
            amount_cents=2500,
            status=PaymentAttempt.Status.PENDING,
            paymob_intention_id="simulated-simulate-success-reference",
            paymob_client_secret=(
                "simulated_client_secret_simulate-success-reference"
            ),
        )

        order = simulate_successful_paymob_payment(
            payment_attempt=payment_attempt,
        )

        payment_attempt.refresh_from_db()
        reservation.refresh_from_db()
        ticket_type.refresh_from_db()

        self.assertEqual(
            payment_attempt.status,
            PaymentAttempt.Status.SUCCESSFUL,
        )
        self.assertEqual(
            payment_attempt.paymob_transaction_id,
            "simulated-txn-simulate-success-reference",
        )
        self.assertEqual(
            reservation.status,
            Reservation.Status.CONFIRMED,
        )
        self.assertEqual(ticket_type.held_quantity, 0)
        self.assertEqual(ticket_type.sold_quantity, 1)
        self.assertEqual(
            Ticket.objects.filter(order=order).count(),
            1,
        )

    @override_settings(PAYMOB_SIMULATION_MODE=False)
    def test_simulate_successful_paymob_payment_requires_simulation_mode(self):
        organizer = User.objects.create_user(
            username="simulationdisableorganizer",
            role=User.Role.ORGANIZER,
        )

        customer = User.objects.create_user(
            username="simulationdisablecustomer",
            role=User.Role.CUSTOMER,
        )

        now = timezone.now()

        event = Event.objects.create(
            organizer=organizer,
            title="Simulation Disabled Event",
            status=Event.Status.PUBLISHED,
            starts_at=now + timedelta(days=1),
            ends_at=now + timedelta(days=1, hours=2),
        )

        ticket_type = TicketType.objects.create(
            event=event,
            name="General Admission",
            price_cents=2500,
            total_quantity=10,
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
            idempotency_key="simulation-disabled-key",
            merchant_reference="simulation-disabled-reference",
            amount_cents=2500,
            status=PaymentAttempt.Status.PENDING,
            paymob_intention_id="simulated-simulation-disabled-reference",
            paymob_client_secret=(
                "simulated_client_secret_simulation-disabled-reference"
            ),
        )

        with self.assertRaises(ValidationError):
            simulate_successful_paymob_payment(
                payment_attempt=payment_attempt,
            )

    def test_finalize_successful_payment_is_idempotent_for_same_transaction(self):
        organizer = User.objects.create_user(
            username="idempotentorganizer",
            role=User.Role.ORGANIZER,
        )

        customer = User.objects.create_user(
            username="idempotentcustomer",
            role=User.Role.CUSTOMER,
        )

        now = timezone.now()

        event = Event.objects.create(
            organizer=organizer,
            title="Idempotent Success Test",
            status=Event.Status.PUBLISHED,
            starts_at=now + timedelta(days=1),
            ends_at=now + timedelta(days=1, hours=2),
        )

        ticket_type = TicketType.objects.create(
            event=event,
            name="General Admission",
            price_cents=2500,
            total_quantity=10,
            held_quantity=2,
            sold_quantity=1,
        )

        reservation = Reservation.objects.create(
            customer=customer,
            ticket_type=ticket_type,
            quantity=2,
            status=Reservation.Status.ACTIVE,
            expires_at=now + timedelta(minutes=10),
        )

        payment_attempt = PaymentAttempt.objects.create(
            reservation=reservation,
            idempotency_key="idempotent-success-key",
            merchant_reference="idempotent-success-reference",
            amount_cents=5000,
            status=PaymentAttempt.Status.PENDING,
        )

        first_order = finalize_successful_payment(
            payment_attempt=payment_attempt,
            paymob_transaction_id="paymob-idempotent-tx",
        )

        second_order = finalize_successful_payment(
            payment_attempt=payment_attempt,
            paymob_transaction_id="paymob-idempotent-tx",
        )

        ticket_type.refresh_from_db()

        self.assertEqual(
            first_order.id,
            second_order.id,
        )

        self.assertEqual(
            Order.objects.filter(
                reservation=reservation
            ).count(),
            1,
        )

        self.assertEqual(
            Ticket.objects.filter(
                order=first_order
            ).count(),
            2,
        )

        self.assertEqual(
            ticket_type.held_quantity,
            0,
        )

        self.assertEqual(
            ticket_type.sold_quantity,
            3,
        )

    def test_finalize_successful_payment_rejects_different_transaction_after_success(self):
        organizer = User.objects.create_user(
            username="differenttxorganizer",
            role=User.Role.ORGANIZER,
        )

        customer = User.objects.create_user(
            username="differenttxcustomer",
            role=User.Role.CUSTOMER,
        )

        now = timezone.now()

        event = Event.objects.create(
            organizer=organizer,
            title="Different Transaction Test",
            status=Event.Status.PUBLISHED,
            starts_at=now + timedelta(days=1),
            ends_at=now + timedelta(days=1, hours=2),
        )

        ticket_type = TicketType.objects.create(
            event=event,
            name="General Admission",
            price_cents=2500,
            total_quantity=10,
            held_quantity=2,
            sold_quantity=1,
        )

        reservation = Reservation.objects.create(
            customer=customer,
            ticket_type=ticket_type,
            quantity=2,
            status=Reservation.Status.ACTIVE,
            expires_at=now + timedelta(minutes=10),
        )

        payment_attempt = PaymentAttempt.objects.create(
            reservation=reservation,
            idempotency_key="different-tx-key",
            merchant_reference="different-tx-reference",
            amount_cents=5000,
            status=PaymentAttempt.Status.PENDING,
        )

        order = finalize_successful_payment(
            payment_attempt=payment_attempt,
            paymob_transaction_id="paymob-original-tx",
        )

        with self.assertRaises(ValidationError):
            finalize_successful_payment(
                payment_attempt=payment_attempt,
                paymob_transaction_id="paymob-different-tx",
            )

        ticket_type.refresh_from_db()

        self.assertEqual(
            Order.objects.filter(
                reservation=reservation
            ).count(),
            1,
        )

        self.assertEqual(
            Ticket.objects.filter(
                order=order
            ).count(),
            2,
        )

        self.assertEqual(ticket_type.held_quantity, 0)
        self.assertEqual(ticket_type.sold_quantity, 3)

    def test_successful_payment_can_require_compensation(self):
        organizer = User.objects.create_user(
            username="compensationorganizer",
            role=User.Role.ORGANIZER,
        )

        customer = User.objects.create_user(
            username="compensationcustomer",
            role=User.Role.CUSTOMER,
        )

        now = timezone.now()

        event = Event.objects.create(
            organizer=organizer,
            title="Compensation Required Test",
            status=Event.Status.PUBLISHED,
            starts_at=now + timedelta(days=1),
            ends_at=now + timedelta(days=1, hours=2),
        )

        ticket_type = TicketType.objects.create(
            event=event,
            name="General Admission",
            price_cents=2500,
            total_quantity=10,
        )

        reservation = Reservation.objects.create(
            customer=customer,
            ticket_type=ticket_type,
            quantity=1,
            status=Reservation.Status.EXPIRED,
            expires_at=now - timedelta(minutes=1),
        )

        payment_attempt = PaymentAttempt.objects.create(
            reservation=reservation,
            idempotency_key="compensation-required-key",
            merchant_reference="compensation-required-reference",
            amount_cents=2500,
            status=PaymentAttempt.Status.SUCCESSFUL,
            paymob_transaction_id="compensation-paymob-tx",
            compensation_status=(
                PaymentAttempt.CompensationStatus.NONE
            ),
        )

        _mark_payment_compensation_required(
            payment_attempt=payment_attempt,
        )

        payment_attempt.refresh_from_db()

        self.assertEqual(
            payment_attempt.compensation_status,
            PaymentAttempt.CompensationStatus.REQUIRED,
        )

    def test_pending_payment_cannot_require_compensation(self):
        payment_attempt = PaymentAttempt(
            status=PaymentAttempt.Status.PENDING,
            compensation_status=(
                PaymentAttempt.CompensationStatus.NONE
            ),
        )

        with self.assertRaises(ValidationError):
            _mark_payment_compensation_required(
                payment_attempt=payment_attempt,
            )

    def test_active_unexpired_reservation_does_not_require_compensation(self):
        reservation = Reservation(
            status=Reservation.Status.ACTIVE,
            expires_at=timezone.now() + timedelta(minutes=10),
        )

        requires_compensation = (
            _payment_success_requires_compensation(
                reservation=reservation,
            )
        )

        self.assertFalse(
            requires_compensation
        )

    def test_cancelled_reservation_requires_compensation(self):
        reservation = Reservation(
            status=Reservation.Status.CANCELLED,
            expires_at=timezone.now() + timedelta(minutes=10),
        )

        requires_compensation = (
            _payment_success_requires_compensation(
                reservation=reservation,
            )
        )

        self.assertTrue(
            requires_compensation
        )

    def test_expired_reservation_requires_compensation(self):
        reservation = Reservation(
            status=Reservation.Status.EXPIRED,
            expires_at=timezone.now() - timedelta(minutes=1),
        )

        requires_compensation = (
            _payment_success_requires_compensation(
                reservation=reservation,
            )
        )

        self.assertTrue(
            requires_compensation
        )

    def test_active_but_expired_reservation_requires_compensation(self):
        reservation = Reservation(
            status=Reservation.Status.ACTIVE,
            expires_at=timezone.now() - timedelta(minutes=1),
        )

        requires_compensation = (
            _payment_success_requires_compensation(
                reservation=reservation,
            )
        )

        self.assertTrue(
            requires_compensation
        )

    def test_late_payment_success_expires_active_reservation_and_releases_hold(self):
        organizer = User.objects.create_user(
            username="latepaymentorganizer",
            role=User.Role.ORGANIZER,
        )

        customer = User.objects.create_user(
            username="latepaymentcustomer",
            role=User.Role.CUSTOMER,
        )

        now = timezone.now()

        event = Event.objects.create(
            organizer=organizer,
            title="Late Payment Expiration Test",
            status=Event.Status.PUBLISHED,
            starts_at=now + timedelta(days=1),
            ends_at=now + timedelta(days=1, hours=2),
        )

        ticket_type = TicketType.objects.create(
            event=event,
            name="General Admission",
            price_cents=2500,
            total_quantity=10,
            held_quantity=2,
            sold_quantity=1,
        )

        reservation = Reservation.objects.create(
            customer=customer,
            ticket_type=ticket_type,
            quantity=2,
            status=Reservation.Status.ACTIVE,
            expires_at=now - timedelta(minutes=1),
        )

        _expire_reservation_for_late_payment_success(
            reservation=reservation,
            ticket_type=ticket_type,
        )

        reservation.refresh_from_db()
        ticket_type.refresh_from_db()

        self.assertEqual(
            reservation.status,
            Reservation.Status.EXPIRED,
        )

        self.assertEqual(
            ticket_type.held_quantity,
            0,
        )

        self.assertEqual(
            ticket_type.sold_quantity,
            1,
        )

    def test_late_payment_success_does_not_release_already_expired_reservation_twice(self):
        organizer = User.objects.create_user(
            username="alreadyexpiredorganizer",
            role=User.Role.ORGANIZER,
        )

        customer = User.objects.create_user(
            username="alreadyexpiredcustomer",
            role=User.Role.CUSTOMER,
        )

        now = timezone.now()

        event = Event.objects.create(
            organizer=organizer,
            title="Already Expired Reservation Test",
            status=Event.Status.PUBLISHED,
            starts_at=now + timedelta(days=1),
            ends_at=now + timedelta(days=1, hours=2),
        )

        ticket_type = TicketType.objects.create(
            event=event,
            name="General Admission",
            price_cents=2500,
            total_quantity=10,
            held_quantity=0,
            sold_quantity=1,
        )

        reservation = Reservation.objects.create(
            customer=customer,
            ticket_type=ticket_type,
            quantity=2,
            status=Reservation.Status.EXPIRED,
            expires_at=now - timedelta(minutes=1),
        )

        _expire_reservation_for_late_payment_success(
            reservation=reservation,
            ticket_type=ticket_type,
        )

        reservation.refresh_from_db()
        ticket_type.refresh_from_db()

        self.assertEqual(
            reservation.status,
            Reservation.Status.EXPIRED,
        )

        self.assertEqual(
            ticket_type.held_quantity,
            0,
        )

        self.assertEqual(
            ticket_type.sold_quantity,
            1,
        )

    def test_late_payment_success_does_not_expire_active_unexpired_reservation(self):
        organizer = User.objects.create_user(
            username="validholdorganizer",
            role=User.Role.ORGANIZER,
        )

        customer = User.objects.create_user(
            username="validholdcustomer",
            role=User.Role.CUSTOMER,
        )

        now = timezone.now()

        event = Event.objects.create(
            organizer=organizer,
            title="Valid Reservation Hold Test",
            status=Event.Status.PUBLISHED,
            starts_at=now + timedelta(days=1),
            ends_at=now + timedelta(days=1, hours=2),
        )

        ticket_type = TicketType.objects.create(
            event=event,
            name="General Admission",
            price_cents=2500,
            total_quantity=10,
            held_quantity=2,
            sold_quantity=1,
        )

        reservation = Reservation.objects.create(
            customer=customer,
            ticket_type=ticket_type,
            quantity=2,
            status=Reservation.Status.ACTIVE,
            expires_at=now + timedelta(minutes=10),
        )

        _expire_reservation_for_late_payment_success(
            reservation=reservation,
            ticket_type=ticket_type,
        )

        reservation.refresh_from_db()
        ticket_type.refresh_from_db()

        self.assertEqual(
            reservation.status,
            Reservation.Status.ACTIVE,
        )

        self.assertEqual(
            ticket_type.held_quantity,
            2,
        )

        self.assertEqual(
            ticket_type.sold_quantity,
            1,
        )

    def test_finalize_successful_payment_requires_compensation_when_reservation_expired(self):
        organizer = User.objects.create_user(
            username="latefinalizeorganizer",
            role=User.Role.ORGANIZER,
        )

        customer = User.objects.create_user(
            username="latefinalizecustomer",
            role=User.Role.CUSTOMER,
        )

        now = timezone.now()

        event = Event.objects.create(
            organizer=organizer,
            title="Late Success Finalization Test",
            status=Event.Status.PUBLISHED,
            starts_at=now + timedelta(days=1),
            ends_at=now + timedelta(days=1, hours=2),
        )

        ticket_type = TicketType.objects.create(
            event=event,
            name="General Admission",
            price_cents=2500,
            total_quantity=10,
            held_quantity=2,
            sold_quantity=1,
        )

        reservation = Reservation.objects.create(
            customer=customer,
            ticket_type=ticket_type,
            quantity=2,
            status=Reservation.Status.ACTIVE,
            expires_at=now - timedelta(minutes=1),
        )

        payment_attempt = PaymentAttempt.objects.create(
            reservation=reservation,
            idempotency_key="late-finalize-key",
            merchant_reference="late-finalize-reference",
            amount_cents=5000,
            status=PaymentAttempt.Status.PENDING,
        )

        order = finalize_successful_payment(
            payment_attempt=payment_attempt,
            paymob_transaction_id="paymob-late-success-tx",
            provider_reference="late-success-ref",
        )

        payment_attempt.refresh_from_db()
        reservation.refresh_from_db()
        ticket_type.refresh_from_db()

        self.assertIsNone(order)

        self.assertEqual(
            payment_attempt.status,
            PaymentAttempt.Status.SUCCESSFUL,
        )

        self.assertEqual(
            payment_attempt.compensation_status,
            PaymentAttempt.CompensationStatus.REQUIRED,
        )

        self.assertEqual(
            reservation.status,
            Reservation.Status.EXPIRED,
        )

        self.assertEqual(
            ticket_type.held_quantity,
            0,
        )

        self.assertEqual(
            ticket_type.sold_quantity,
            1,
        )

        self.assertFalse(
            Order.objects.filter(
                reservation=reservation,
            ).exists()
        )


class PaymobClientTests(TestCase):
    @override_settings(
        PAYMOB_PUBLIC_KEY="paymob-public-key",
        PAYMOB_BASE_URL="https://accept.paymob.com",
        PAYMOB_SIMULATION_MODE=False,
    )
    def test_build_unified_checkout_url(self):
        checkout_url = build_unified_checkout_url(
            client_secret="client-secret-123",
        )

        self.assertEqual(
            checkout_url,
            (
                "https://accept.paymob.com/unifiedcheckout/"
                "?publicKey=paymob-public-key"
                "&clientSecret=client-secret-123"
            ),
        )

    @override_settings(PAYMOB_SIMULATION_MODE=True)
    def test_build_unified_checkout_url_uses_simulation_mode(self):
        checkout_url = build_unified_checkout_url(
            client_secret="client-secret-123",
        )

        self.assertEqual(
            checkout_url,
            (
                "http://localhost:8000/payments/simulated-checkout/"
                "?clientSecret=client-secret-123"
                "&simulated=true"
            ),
        )

    @override_settings(
        PAYMOB_SECRET_KEY="paymob-secret-key",
        PAYMOB_INTEGRATION_ID="12345",
    )
    @patch("apps.payments.providers.paymob.requests.post")
    def test_create_payment_intention_returns_client_secret(self, mock_post):
        response = Mock()
        response.ok = True
        response.json.return_value = {
            "id": "intention-123",
            "client_secret": "client-secret-123",
        }
        mock_post.return_value = response

        intention = PaymobClient().create_payment_intention(
            amount_cents=2500,
            currency="EGP",
            merchant_reference="pay_merchant_reference",
            billing_data={
                "first_name": "Test",
                "last_name": "Customer",
                "email": "customer@example.com",
                "phone_number": "+201000000000",
            },
            customer={
                "first_name": "Test",
                "last_name": "Customer",
                "email": "customer@example.com",
            },
            items=[
                {
                    "name": "General Admission",
                    "amount": 2500,
                    "description": "Event ticket",
                    "quantity": 1,
                }
            ],
            extras={
                "reservation_id": "reservation-123",
            },
        )

        self.assertEqual(
            intention.intention_id,
            "intention-123",
        )
        self.assertEqual(
            intention.client_secret,
            "client-secret-123",
        )

        mock_post.assert_called_once()
        _, kwargs = mock_post.call_args

        self.assertEqual(
            kwargs["headers"]["Authorization"],
            "Token paymob-secret-key",
        )
        self.assertEqual(
            kwargs["json"]["payment_methods"],
            [12345],
        )
        self.assertEqual(
            kwargs["json"]["special_reference"],
            "pay_merchant_reference",
        )

    @override_settings(
        PAYMOB_SECRET_KEY="paymob-secret-key",
        PAYMOB_INTEGRATION_ID="12345",
    )
    @patch("apps.payments.providers.paymob.requests.post")
    def test_create_payment_intention_raises_for_paymob_error(
        self,
        mock_post,
    ):
        response = Mock()
        response.ok = False
        response.status_code = 401
        response.text = "Unauthorized"
        mock_post.return_value = response

        with self.assertRaises(PaymobClientError):
            PaymobClient().create_payment_intention(
                amount_cents=2500,
                currency="EGP",
                merchant_reference="pay_merchant_reference",
                billing_data={},
                customer={},
                items=[],
            )

    def test_finalize_successful_payment_requires_compensation_when_reservation_cancelled(self):
        organizer = User.objects.create_user(
            username="cancelledfinalizeorganizer",
            role=User.Role.ORGANIZER,
        )

        customer = User.objects.create_user(
            username="cancelledfinalizecustomer",
            role=User.Role.CUSTOMER,
        )

        now = timezone.now()

        event = Event.objects.create(
            organizer=organizer,
            title="Cancelled Late Success Test",
            status=Event.Status.PUBLISHED,
            starts_at=now + timedelta(days=1),
            ends_at=now + timedelta(days=1, hours=2),
        )

        ticket_type = TicketType.objects.create(
            event=event,
            name="General Admission",
            price_cents=2500,
            total_quantity=10,
            held_quantity=0,
            sold_quantity=1,
        )

        reservation = Reservation.objects.create(
            customer=customer,
            ticket_type=ticket_type,
            quantity=2,
            status=Reservation.Status.CANCELLED,
            expires_at=now + timedelta(minutes=10),
        )

        payment_attempt = PaymentAttempt.objects.create(
            reservation=reservation,
            idempotency_key="cancelled-finalize-key",
            merchant_reference="cancelled-finalize-reference",
            amount_cents=5000,
            status=PaymentAttempt.Status.PENDING,
        )

        order = finalize_successful_payment(
            payment_attempt=payment_attempt,
            paymob_transaction_id="paymob-cancelled-success-tx",
            provider_reference="cancelled-success-ref",
        )

        payment_attempt.refresh_from_db()
        reservation.refresh_from_db()
        ticket_type.refresh_from_db()

        self.assertIsNone(order)

        self.assertEqual(
            payment_attempt.status,
            PaymentAttempt.Status.SUCCESSFUL,
        )

        self.assertEqual(
            payment_attempt.compensation_status,
            PaymentAttempt.CompensationStatus.REQUIRED,
        )

        self.assertEqual(
            reservation.status,
            Reservation.Status.CANCELLED,
        )

        self.assertEqual(ticket_type.held_quantity, 0)
        self.assertEqual(ticket_type.sold_quantity, 1)

        self.assertFalse(
            Order.objects.filter(
                reservation=reservation,
            ).exists()
        )

    def test_late_success_compensation_is_idempotent_for_same_transaction(self):
        organizer = User.objects.create_user(
            username="lateidempotentorganizer",
            role=User.Role.ORGANIZER,
        )

        customer = User.objects.create_user(
            username="lateidempotentcustomer",
            role=User.Role.CUSTOMER,
        )

        now = timezone.now()

        event = Event.objects.create(
            organizer=organizer,
            title="Late Success Idempotency Test",
            status=Event.Status.PUBLISHED,
            starts_at=now + timedelta(days=1),
            ends_at=now + timedelta(days=1, hours=2),
        )

        ticket_type = TicketType.objects.create(
            event=event,
            name="General Admission",
            price_cents=2500,
            total_quantity=10,
            held_quantity=2,
            sold_quantity=1,
        )

        reservation = Reservation.objects.create(
            customer=customer,
            ticket_type=ticket_type,
            quantity=2,
            status=Reservation.Status.ACTIVE,
            expires_at=now - timedelta(minutes=1),
        )

        payment_attempt = PaymentAttempt.objects.create(
            reservation=reservation,
            idempotency_key="late-idempotent-key",
            merchant_reference="late-idempotent-reference",
            amount_cents=5000,
            status=PaymentAttempt.Status.PENDING,
        )

        first_result = finalize_successful_payment(
            payment_attempt=payment_attempt,
            paymob_transaction_id="paymob-late-idempotent-tx",
        )

        second_result = finalize_successful_payment(
            payment_attempt=payment_attempt,
            paymob_transaction_id="paymob-late-idempotent-tx",
        )

        payment_attempt.refresh_from_db()
        reservation.refresh_from_db()
        ticket_type.refresh_from_db()

        self.assertIsNone(first_result)
        self.assertIsNone(second_result)

        self.assertEqual(
            payment_attempt.status,
            PaymentAttempt.Status.SUCCESSFUL,
        )

        self.assertEqual(
            payment_attempt.compensation_status,
            PaymentAttempt.CompensationStatus.REQUIRED,
        )

        self.assertEqual(
            reservation.status,
            Reservation.Status.EXPIRED,
        )

        self.assertEqual(ticket_type.held_quantity, 0)
        self.assertEqual(ticket_type.sold_quantity, 1)

        self.assertFalse(
            Order.objects.filter(
                reservation=reservation,
            ).exists()
        )


class PaymobPaymentIntentionDataTests(TestCase):
    @override_settings(
        PAYMOB_CURRENCY="EGP",
        PAYMOB_BILLING_COUNTRY="EG",
        PAYMOB_DEFAULT_BILLING_PHONE_NUMBER="+201000000000",
    )
    def test_build_paymob_payment_intention_data_from_payment_attempt(self):
        organizer = User.objects.create_user(
            username="payloadorganizer",
            role=User.Role.ORGANIZER,
        )

        customer = User.objects.create_user(
            username="payloadcustomer",
            email="payloadcustomer@example.com",
            first_name="Payload",
            last_name="Customer",
            role=User.Role.CUSTOMER,
        )

        now = timezone.now()

        event = Event.objects.create(
            organizer=organizer,
            title="Payload Event",
            status=Event.Status.PUBLISHED,
            starts_at=now + timedelta(days=1),
            ends_at=now + timedelta(days=1, hours=2),
        )

        ticket_type = TicketType.objects.create(
            event=event,
            name="General Admission",
            price_cents=2500,
            total_quantity=100,
            held_quantity=2,
        )

        reservation = Reservation.objects.create(
            customer=customer,
            ticket_type=ticket_type,
            quantity=2,
            status=Reservation.Status.ACTIVE,
            expires_at=now + timedelta(minutes=10),
        )

        payment_attempt = PaymentAttempt.objects.create(
            reservation=reservation,
            idempotency_key="payload-idempotency-key",
            merchant_reference="payload-merchant-reference",
            amount_cents=5000,
            status=PaymentAttempt.Status.PENDING,
        )

        data = build_paymob_payment_intention_data(
            payment_attempt=payment_attempt,
        )

        self.assertEqual(data["amount_cents"], 5000)
        self.assertEqual(data["currency"], "EGP")
        self.assertEqual(
            data["merchant_reference"],
            "payload-merchant-reference",
        )

        self.assertEqual(
            data["billing_data"]["email"],
            "payloadcustomer@example.com",
        )
        self.assertEqual(
            data["billing_data"]["phone_number"],
            "+201000000000",
        )
        self.assertEqual(
            data["billing_data"]["country"],
            "EG",
        )

        self.assertEqual(
            data["customer"]["first_name"],
            "Payload",
        )

        self.assertEqual(
            data["items"],
            [
                {
                    "name": "Payload Event - General Admission",
                    "amount": 5000,
                    "description": "2 ticket(s) for Payload Event",
                    "quantity": 1,
                }
            ],
        )

        self.assertEqual(
            data["extras"]["reservation_id"],
            reservation.id,
        )
        self.assertEqual(
            data["extras"]["payment_attempt_id"],
            payment_attempt.id,
        )


class CreatePaymobPaymentIntentionTests(TestCase):
    class FakePaymobClient:
        def __init__(self):
            self.received_data = None

        def create_payment_intention(self, **data):
            self.received_data = data
            return PaymobPaymentIntention(
                intention_id="paymob-intention-123",
                client_secret="client-secret-123",
                raw_response={
                    "id": "paymob-intention-123",
                    "client_secret": "client-secret-123",
                },
            )

    @override_settings(
        PAYMOB_CURRENCY="EGP",
        PAYMOB_BILLING_COUNTRY="EG",
        PAYMOB_DEFAULT_BILLING_PHONE_NUMBER="+201000000000",
    )
    def test_create_paymob_payment_intention_updates_attempt(self):
        organizer = User.objects.create_user(
            username="createintentionorganizer",
            role=User.Role.ORGANIZER,
        )

        customer = User.objects.create_user(
            username="createintentioncustomer",
            email="createintention@example.com",
            role=User.Role.CUSTOMER,
        )

        now = timezone.now()

        event = Event.objects.create(
            organizer=organizer,
            title="Create Intention Event",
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
            idempotency_key="create-intention-key",
            merchant_reference="create-intention-reference",
            amount_cents=2500,
            status=PaymentAttempt.Status.PENDING,
        )

        fake_client = self.FakePaymobClient()

        intention = create_paymob_payment_intention(
            payment_attempt=payment_attempt,
            paymob_client=fake_client,
        )

        payment_attempt.refresh_from_db()

        self.assertEqual(
            intention.client_secret,
            "client-secret-123",
        )
        self.assertEqual(
            payment_attempt.paymob_intention_id,
            "paymob-intention-123",
        )
        self.assertEqual(
            payment_attempt.paymob_client_secret,
            "client-secret-123",
        )
        self.assertEqual(
            fake_client.received_data["merchant_reference"],
            "create-intention-reference",
        )

    @override_settings(
        PAYMOB_SIMULATION_MODE=True,
        PAYMOB_CURRENCY="EGP",
        PAYMOB_BILLING_COUNTRY="EG",
        PAYMOB_DEFAULT_BILLING_PHONE_NUMBER="+201000000000",
    )
    @patch("apps.payments.services.PaymobClient")
    def test_create_paymob_payment_intention_uses_simulation_mode(
        self,
        mock_paymob_client,
    ):
        organizer = User.objects.create_user(
            username="simulatedintentionorganizer",
            role=User.Role.ORGANIZER,
        )

        customer = User.objects.create_user(
            username="simulatedintentioncustomer",
            email="simulatedintention@example.com",
            role=User.Role.CUSTOMER,
        )

        now = timezone.now()

        event = Event.objects.create(
            organizer=organizer,
            title="Simulated Intention Event",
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
            idempotency_key="simulated-intention-key",
            merchant_reference="simulated-intention-reference",
            amount_cents=2500,
            status=PaymentAttempt.Status.PENDING,
        )

        intention = create_paymob_payment_intention(
            payment_attempt=payment_attempt,
        )

        payment_attempt.refresh_from_db()

        mock_paymob_client.assert_not_called()
        self.assertEqual(
            intention.intention_id,
            "simulated-simulated-intention-reference",
        )
        self.assertEqual(
            intention.client_secret,
            "simulated_client_secret_simulated-intention-reference",
        )
        self.assertEqual(
            payment_attempt.paymob_intention_id,
            intention.intention_id,
        )
        self.assertEqual(
            payment_attempt.paymob_client_secret,
            intention.client_secret,
        )

    def test_create_paymob_payment_intention_reuses_existing_client_secret(
        self,
    ):
        organizer = User.objects.create_user(
            username="reuseintentionorganizer",
            role=User.Role.ORGANIZER,
        )

        customer = User.objects.create_user(
            username="reuseintentioncustomer",
            email="reuseintention@example.com",
            role=User.Role.CUSTOMER,
        )

        now = timezone.now()

        event = Event.objects.create(
            organizer=organizer,
            title="Reuse Intention Event",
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
            idempotency_key="reuse-intention-key",
            merchant_reference="reuse-intention-reference",
            amount_cents=2500,
            status=PaymentAttempt.Status.PENDING,
            paymob_intention_id="existing-intention-id",
            paymob_client_secret="existing-client-secret",
        )

        fake_client = self.FakePaymobClient()

        intention = create_paymob_payment_intention(
            payment_attempt=payment_attempt,
            paymob_client=fake_client,
        )

        self.assertEqual(
            intention.intention_id,
            "existing-intention-id",
        )
        self.assertEqual(
            intention.client_secret,
            "existing-client-secret",
        )
        self.assertIsNone(fake_client.received_data)


class StartPaymentApiTests(APITestCase):
    @override_settings(
        PAYMOB_SECRET_KEY="paymob-secret-key",
        PAYMOB_PUBLIC_KEY="paymob-public-key",
        PAYMOB_BASE_URL="https://accept.paymob.com",
        PAYMOB_INTEGRATION_ID="12345",
        PAYMOB_SIMULATION_MODE=False,
        PAYMOB_CURRENCY="EGP",
        PAYMOB_BILLING_COUNTRY="EG",
        PAYMOB_DEFAULT_BILLING_PHONE_NUMBER="+201000000000",
    )
    @patch("apps.payments.providers.paymob.requests.post")
    def test_customer_can_start_paymob_checkout(self, mock_post):
        response = Mock()
        response.ok = True
        response.json.return_value = {
            "id": "api-paymob-intention-id",
            "client_secret": "api-client-secret",
        }
        mock_post.return_value = response

        organizer = User.objects.create_user(
            username="apistartorganizer",
            role=User.Role.ORGANIZER,
        )

        customer = User.objects.create_user(
            username="apistartcustomer",
            email="apistart@example.com",
            role=User.Role.CUSTOMER,
        )

        now = timezone.now()

        event = Event.objects.create(
            organizer=organizer,
            title="API Start Event",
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

        self.client.force_authenticate(user=customer)

        api_response = self.client.post(
            reverse("payment_start"),
            {
                "reservation_id": reservation.id,
            },
            HTTP_IDEMPOTENCY_KEY="api-start-idempotency-key",
            format="json",
        )

        self.assertEqual(
            api_response.status_code,
            status.HTTP_201_CREATED,
        )
        self.assertEqual(
            api_response.data["paymob_intention_id"],
            "api-paymob-intention-id",
        )
        self.assertEqual(
            api_response.data["client_secret"],
            "api-client-secret",
        )
        self.assertEqual(
            api_response.data["checkout_url"],
            (
                "https://accept.paymob.com/unifiedcheckout/"
                "?publicKey=paymob-public-key"
                "&clientSecret=api-client-secret"
            ),
        )

        payment_attempt = PaymentAttempt.objects.get(
            id=api_response.data["payment_attempt_id"],
        )

        self.assertEqual(
            payment_attempt.reservation_id,
            reservation.id,
        )
        self.assertEqual(
            payment_attempt.idempotency_key,
            "api-start-idempotency-key",
        )
        self.assertEqual(
            payment_attempt.paymob_client_secret,
            "api-client-secret",
        )


class SimulateSuccessfulPaymentApiTests(APITestCase):
    @override_settings(PAYMOB_SIMULATION_MODE=True)
    def test_customer_can_simulate_successful_payment(self):
        organizer = User.objects.create_user(
            username="apisimulatesuccessorganizer",
            role=User.Role.ORGANIZER,
        )

        customer = User.objects.create_user(
            username="apisimulatesuccesscustomer",
            role=User.Role.CUSTOMER,
        )

        now = timezone.now()

        event = Event.objects.create(
            organizer=organizer,
            title="API Simulated Success Event",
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
            idempotency_key="api-simulate-success-key",
            merchant_reference="api-simulate-success-reference",
            amount_cents=2500,
            status=PaymentAttempt.Status.PENDING,
            paymob_intention_id="simulated-api-simulate-success-reference",
            paymob_client_secret=(
                "simulated_client_secret_api-simulate-success-reference"
            ),
        )

        self.client.force_authenticate(user=customer)

        api_response = self.client.post(
            reverse("payment_simulate_success"),
            {
                "payment_attempt_id": payment_attempt.id,
            },
            format="json",
        )

        payment_attempt.refresh_from_db()
        reservation.refresh_from_db()
        ticket_type.refresh_from_db()

        self.assertEqual(
            api_response.status_code,
            status.HTTP_200_OK,
        )
        self.assertEqual(
            api_response.data["payment_status"],
            PaymentAttempt.Status.SUCCESSFUL,
        )
        self.assertEqual(
            api_response.data["compensation_status"],
            PaymentAttempt.CompensationStatus.NONE,
        )
        self.assertIsNotNone(api_response.data["order_id"])
        self.assertEqual(
            reservation.status,
            Reservation.Status.CONFIRMED,
        )
        self.assertEqual(ticket_type.held_quantity, 0)
        self.assertEqual(ticket_type.sold_quantity, 1)


class PaymentStatusApiTests(APITestCase):
    @override_settings(PAYMOB_SIMULATION_MODE=True)
    def test_customer_can_view_successful_payment_status(self):
        organizer = User.objects.create_user(
            username="apistatusorganizer",
            role=User.Role.ORGANIZER,
        )

        customer = User.objects.create_user(
            username="apistatuscustomer",
            role=User.Role.CUSTOMER,
        )

        now = timezone.now()

        event = Event.objects.create(
            organizer=organizer,
            title="API Status Event",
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
            idempotency_key="api-status-key",
            merchant_reference="api-status-reference",
            amount_cents=2500,
            status=PaymentAttempt.Status.PENDING,
            paymob_intention_id="simulated-api-status-reference",
            paymob_client_secret=(
                "simulated_client_secret_api-status-reference"
            ),
        )

        order = simulate_successful_paymob_payment(
            payment_attempt=payment_attempt,
        )

        self.client.force_authenticate(user=customer)

        api_response = self.client.get(
            reverse(
                "payment_status",
                kwargs={
                    "payment_attempt_id": payment_attempt.id,
                },
            )
        )

        self.assertEqual(
            api_response.status_code,
            status.HTTP_200_OK,
        )
        self.assertEqual(
            api_response.data["payment_status"],
            PaymentAttempt.Status.SUCCESSFUL,
        )
        self.assertEqual(
            api_response.data["compensation_status"],
            PaymentAttempt.CompensationStatus.NONE,
        )
        self.assertEqual(
            api_response.data["order"]["id"],
            order.id,
        )
        self.assertEqual(
            api_response.data["order"]["ticket_count"],
            1,
        )
        self.assertEqual(
            len(api_response.data["order"]["tickets"]),
            1,
        )


@override_settings(PAYMOB_INTEGRATION_ID="123")
class PaymobWebhookTests(APITestCase):
    def _create_pending_payment_attempt(
        self,
        *,
        merchant_reference="webhook-merchant-reference",
    ):
        organizer = User.objects.create_user(
            username=f"{merchant_reference}-organizer",
            role=User.Role.ORGANIZER,
        )

        customer = User.objects.create_user(
            username=f"{merchant_reference}-customer",
            email=f"{merchant_reference}@example.com",
            role=User.Role.CUSTOMER,
        )

        now = timezone.now()

        event = Event.objects.create(
            organizer=organizer,
            title="Webhook Event",
            status=Event.Status.PUBLISHED,
            starts_at=now + timedelta(days=1),
            ends_at=now + timedelta(days=1, hours=2),
        )

        ticket_type = TicketType.objects.create(
            event=event,
            name="General Admission",
            price_cents=2500,
            total_quantity=100,
            held_quantity=2,
        )

        reservation = Reservation.objects.create(
            customer=customer,
            ticket_type=ticket_type,
            quantity=2,
            status=Reservation.Status.ACTIVE,
            expires_at=now + timedelta(minutes=10),
        )

        payment_attempt = PaymentAttempt.objects.create(
            reservation=reservation,
            idempotency_key=f"{merchant_reference}-key",
            merchant_reference=merchant_reference,
            amount_cents=5000,
            status=PaymentAttempt.Status.PENDING,
        )

        return payment_attempt

    def _transaction_payload(
        self,
        *,
        merchant_reference="webhook-merchant-reference",
        success=True,
        pending=False,
    ):
        return {
            "type": "TRANSACTION",
            "obj": {
                "amount_cents": 5000,
                "created_at": "2026-08-12T10:00:00.000000",
                "currency": "EGP",
                "error_occured": False,
                "has_parent_transaction": False,
                "id": 12345,
                "integration_id": 123,
                "is_3d_secure": True,
                "is_auth": False,
                "is_capture": False,
                "is_refunded": False,
                "is_standalone_payment": True,
                "is_voided": False,
                "order": {
                    "id": 98765,
                    "merchant_order_id": merchant_reference,
                },
                "owner": 111,
                "pending": pending,
                "source_data": {
                    "pan": "2346",
                    "sub_type": "MasterCard",
                    "type": "card",
                },
                "success": success,
            },
        }

    def test_compute_transaction_hmac_uses_documented_field_order(self):
        payload = self._transaction_payload()

        concatenated_values = (
            "5000"
            "2026-08-12T10:00:00.000000"
            "EGP"
            "false"
            "false"
            "12345"
            "123"
            "true"
            "false"
            "false"
            "false"
            "true"
            "false"
            "98765"
            "111"
            "false"
            "2346"
            "MasterCard"
            "card"
            "true"
        )
        expected_hmac = hmac_lib.new(
            b"paymob-hmac-secret",
            concatenated_values.encode(),
            hashlib.sha512,
        ).hexdigest()

        self.assertEqual(
            compute_transaction_hmac(
                payload=payload,
                hmac_secret="paymob-hmac-secret",
            ),
            expected_hmac,
        )

    def test_process_paymob_transaction_webhook_finalizes_success(self):
        payment_attempt = self._create_pending_payment_attempt(
            merchant_reference="webhook-process-reference",
        )

        result = process_paymob_transaction_webhook(
            payload=self._transaction_payload(
                merchant_reference="webhook-process-reference",
            ),
        )

        payment_attempt.refresh_from_db()
        payment_attempt.reservation.refresh_from_db()
        payment_attempt.reservation.ticket_type.refresh_from_db()

        self.assertTrue(result["processed"])
        self.assertEqual(
            payment_attempt.status,
            PaymentAttempt.Status.SUCCESSFUL,
        )
        self.assertEqual(
            payment_attempt.paymob_transaction_id,
            "12345",
        )
        self.assertEqual(
            payment_attempt.provider_reference,
            "98765",
        )
        self.assertEqual(
            payment_attempt.reservation.status,
            Reservation.Status.CONFIRMED,
        )
        self.assertTrue(
            Order.objects.filter(
                payment_attempt=payment_attempt,
            ).exists()
        )
        self.assertTrue(
            AuditLog.objects.filter(
                action="paymob.webhook.success",
                target_type="payments.PaymentAttempt",
                target_id=str(payment_attempt.id),
                metadata__paymob_transaction_id="12345",
                metadata__merchant_reference="webhook-process-reference",
            ).exists()
        )

    def test_process_paymob_transaction_webhook_ignores_pending_transaction(self):
        payment_attempt = self._create_pending_payment_attempt(
            merchant_reference="webhook-pending-reference",
        )

        result = process_paymob_transaction_webhook(
            payload=self._transaction_payload(
                merchant_reference="webhook-pending-reference",
                pending=True,
            ),
        )

        payment_attempt.refresh_from_db()

        self.assertFalse(result["processed"])
        self.assertEqual(
            payment_attempt.status,
            PaymentAttempt.Status.PENDING,
        )
        self.assertFalse(
            Order.objects.filter(
                payment_attempt=payment_attempt,
            ).exists()
        )

    def test_process_paymob_transaction_webhook_marks_failure(self):
        payment_attempt = self._create_pending_payment_attempt(
            merchant_reference="webhook-failed-reference",
        )

        result = process_paymob_transaction_webhook(
            payload=self._transaction_payload(
                merchant_reference="webhook-failed-reference",
                success=False,
            ),
        )

        payment_attempt.refresh_from_db()

        self.assertTrue(result["processed"])
        self.assertEqual(
            payment_attempt.status,
            PaymentAttempt.Status.FAILED,
        )
        self.assertFalse(
            Order.objects.filter(
                payment_attempt=payment_attempt,
            ).exists()
        )

    def test_process_paymob_transaction_webhook_rejects_amount_mismatch(self):
        payment_attempt = self._create_pending_payment_attempt(
            merchant_reference="webhook-amount-mismatch-reference",
        )

        payload = self._transaction_payload(
            merchant_reference="webhook-amount-mismatch-reference",
        )
        payload["obj"]["amount_cents"] = 4000

        with self.assertRaises(ValidationError):
            process_paymob_transaction_webhook(
                payload=payload,
            )

        payment_attempt.refresh_from_db()

        self.assertEqual(
            payment_attempt.status,
            PaymentAttempt.Status.PENDING,
        )
        self.assertFalse(
            Order.objects.filter(
                payment_attempt=payment_attempt,
            ).exists()
        )

    @override_settings(PAYMOB_INTEGRATION_ID="123")
    def test_process_paymob_transaction_webhook_rejects_wrong_integration(self):
        payment_attempt = self._create_pending_payment_attempt(
            merchant_reference="webhook-integration-mismatch-reference",
        )

        payload = self._transaction_payload(
            merchant_reference="webhook-integration-mismatch-reference",
        )
        payload["obj"]["integration_id"] = 999

        with self.assertRaises(ValidationError):
            process_paymob_transaction_webhook(
                payload=payload,
            )

        payment_attempt.refresh_from_db()

        self.assertEqual(
            payment_attempt.status,
            PaymentAttempt.Status.PENDING,
        )
        self.assertFalse(
            Order.objects.filter(
                payment_attempt=payment_attempt,
            ).exists()
        )

    def test_process_paymob_transaction_webhook_is_idempotent_for_failure(self):
        payment_attempt = self._create_pending_payment_attempt(
            merchant_reference="webhook-failed-idempotent-reference",
        )

        payload = self._transaction_payload(
            merchant_reference="webhook-failed-idempotent-reference",
            success=False,
        )

        first_result = process_paymob_transaction_webhook(
            payload=payload,
        )
        second_result = process_paymob_transaction_webhook(
            payload=payload,
        )

        payment_attempt.refresh_from_db()

        self.assertTrue(first_result["processed"])
        self.assertTrue(second_result["processed"])
        self.assertEqual(
            payment_attempt.status,
            PaymentAttempt.Status.FAILED,
        )
        self.assertFalse(
            Order.objects.filter(
                payment_attempt=payment_attempt,
            ).exists()
        )

    @override_settings(PAYMOB_HMAC_SECRET="paymob-hmac-secret")
    def test_paymob_webhook_accepts_valid_hmac(self):
        payment_attempt = self._create_pending_payment_attempt(
            merchant_reference="webhook-api-reference",
        )
        payload = self._transaction_payload(
            merchant_reference="webhook-api-reference",
        )
        valid_hmac = compute_transaction_hmac(
            payload=payload,
        )

        response = self.client.post(
            f"{reverse('paymob_webhook')}?hmac={valid_hmac}",
            payload,
            format="json",
        )

        self.assertEqual(
            response.status_code,
            status.HTTP_202_ACCEPTED,
        )
        self.assertTrue(response.data["processed"])

        payment_attempt.refresh_from_db()

        self.assertEqual(
            payment_attempt.status,
            PaymentAttempt.Status.SUCCESSFUL,
        )

    @override_settings(PAYMOB_HMAC_SECRET="paymob-hmac-secret")
    def test_paymob_webhook_is_idempotent_for_duplicate_success(self):
        payment_attempt = self._create_pending_payment_attempt(
            merchant_reference="webhook-api-idempotent-reference",
        )
        payload = self._transaction_payload(
            merchant_reference="webhook-api-idempotent-reference",
        )
        valid_hmac = compute_transaction_hmac(
            payload=payload,
        )
        webhook_url = f"{reverse('paymob_webhook')}?hmac={valid_hmac}"

        first_response = self.client.post(
            webhook_url,
            payload,
            format="json",
        )
        second_response = self.client.post(
            webhook_url,
            payload,
            format="json",
        )

        self.assertEqual(
            first_response.status_code,
            status.HTTP_202_ACCEPTED,
        )
        self.assertEqual(
            second_response.status_code,
            status.HTTP_202_ACCEPTED,
        )

        payment_attempt.refresh_from_db()

        self.assertEqual(
            payment_attempt.status,
            PaymentAttempt.Status.SUCCESSFUL,
        )
        self.assertEqual(
            Order.objects.filter(
                payment_attempt=payment_attempt,
            ).count(),
            1,
        )

    @override_settings(PAYMOB_HMAC_SECRET="paymob-hmac-secret")
    def test_paymob_webhook_rejects_invalid_hmac(self):
        response = self.client.post(
            f"{reverse('paymob_webhook')}?hmac=invalid",
            self._transaction_payload(),
            format="json",
        )

        self.assertEqual(
            response.status_code,
            status.HTTP_400_BAD_REQUEST,
        )
