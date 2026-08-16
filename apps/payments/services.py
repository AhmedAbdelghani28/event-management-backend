from django.conf import settings
from django.core.exceptions import ValidationError
from django.utils import timezone
from .models import PaymentAttempt
from .providers.paymob import (
    PaymobClient,
    PaymobPaymentIntention,
    SimulatedPaymobClient,
)
from uuid import uuid4
from apps.events.models import TicketType
from apps.reservations.models import Reservation
from django.db import transaction
from apps.audit.services import record_audit_log
from apps.notifications.services import send_payment_failed_email
from apps.orders.services import (
    _create_order_for_successful_payment,
)

def _validate_payment_customer(
        *,
        reservation,
        customer,
):
    if customer.role != customer.Role.CUSTOMER:
        raise ValidationError(
            {"customer": "Only customers can start payments."}
        )

    if reservation.customer_id != customer.id:
        raise ValidationError(
            {
                "reservation":
                    "You cannot start a payment for another customer's reservation."
            }
        )


def _validate_payment_reservation_status(
        *,
        reservation,
):
    if reservation.status != reservation.Status.ACTIVE:
        raise ValidationError(
            {
                "reservation":
                    "Payments can only be started for active reservations."
            }
        )


def _validate_payment_reservation_not_expired(
        *,
        reservation,
):
    if reservation.expires_at <= timezone.now():
        raise ValidationError(
            {
                "reservation":
                    "Payments cannot be started for expired reservations."
            }
        )


def _calculate_payment_amount(
        *,
        reservation,
):
    return (
            reservation.quantity
            * reservation.ticket_type.price_cents
    )


def _validate_idempotency_key(
        *,
        idempotency_key,
):
    if not idempotency_key or not idempotency_key.strip():
        raise ValidationError(
            {"idempotency_key": "Idempotency key is required."}
        )


def _get_existing_idempotent_payment_attempt(
        *,
        reservation,
        idempotency_key,
        amount_cents,
):
    existing_attempt = (
        PaymentAttempt.objects
        .filter(idempotency_key=idempotency_key)
        .first()
    )

    if existing_attempt is None:
        return None

    if (
            existing_attempt.reservation_id != reservation.id
            or existing_attempt.amount_cents != amount_cents
    ):
        raise ValidationError(
            {
                "idempotency_key":
                    "This idempotency key was already used for a different payment request."
            }
        )

    return existing_attempt


def _generate_merchant_reference():
    return f"pay_{uuid4().hex}"


def _get_paymob_customer_email(*, customer):
    email = (customer.email or "").strip()

    if not email:
        raise ValidationError(
            {"customer": "Customer email is required for Paymob checkout."}
        )

    return email


def _get_paymob_customer_name_parts(*, customer):
    first_name = (customer.first_name or "").strip()
    last_name = (customer.last_name or "").strip()

    if not first_name:
        first_name = customer.username

    if not last_name:
        last_name = "Customer"

    return first_name, last_name


def _build_paymob_billing_data(*, customer):
    first_name, last_name = _get_paymob_customer_name_parts(
        customer=customer,
    )

    return {
        "first_name": first_name,
        "last_name": last_name,
        "email": _get_paymob_customer_email(customer=customer),
        "phone_number": settings.PAYMOB_DEFAULT_BILLING_PHONE_NUMBER,
        "apartment": "NA",
        "floor": "NA",
        "street": "NA",
        "building": "NA",
        "shipping_method": "NA",
        "postal_code": "NA",
        "city": "NA",
        "country": settings.PAYMOB_BILLING_COUNTRY,
        "state": "NA",
    }


def _build_paymob_customer(*, customer):
    first_name, last_name = _get_paymob_customer_name_parts(
        customer=customer,
    )

    return {
        "first_name": first_name,
        "last_name": last_name,
        "email": _get_paymob_customer_email(customer=customer),
    }


def _build_paymob_items(*, payment_attempt):
    reservation = payment_attempt.reservation
    ticket_type = reservation.ticket_type
    event = ticket_type.event

    return [
        {
            "name": f"{event.title} - {ticket_type.name}",
            "amount": payment_attempt.amount_cents,
            "description": (
                f"{reservation.quantity} ticket(s) for {event.title}"
            ),
            "quantity": 1,
        }
    ]


def build_paymob_payment_intention_data(*, payment_attempt):
    reservation = payment_attempt.reservation
    ticket_type = reservation.ticket_type

    return {
        "amount_cents": payment_attempt.amount_cents,
        "currency": settings.PAYMOB_CURRENCY,
        "merchant_reference": payment_attempt.merchant_reference,
        "billing_data": _build_paymob_billing_data(
            customer=reservation.customer,
        ),
        "customer": _build_paymob_customer(
            customer=reservation.customer,
        ),
        "items": _build_paymob_items(
            payment_attempt=payment_attempt,
        ),
        "extras": {
            "payment_attempt_id": payment_attempt.id,
            "reservation_id": reservation.id,
            "ticket_type_id": ticket_type.id,
            "event_id": ticket_type.event_id,
        },
    }


def create_paymob_payment_intention(
    *,
    payment_attempt,
    paymob_client=None,
):
    if payment_attempt.status != PaymentAttempt.Status.PENDING:
        raise ValidationError(
            {
                "payment":
                    "Only pending payment attempts can create Paymob intentions."
            }
        )

    if payment_attempt.paymob_client_secret:
        return PaymobPaymentIntention(
            intention_id=payment_attempt.paymob_intention_id,
            client_secret=payment_attempt.paymob_client_secret,
            raw_response={},
        )

    if payment_attempt.paymob_intention_id:
        raise ValidationError(
            {
                "payment":
                    "Paymob payment intention was already created."
            }
        )

    intention_data = build_paymob_payment_intention_data(
        payment_attempt=payment_attempt,
    )

    if paymob_client:
        client = paymob_client
    elif settings.PAYMOB_SIMULATION_MODE:
        client = SimulatedPaymobClient()
    else:
        client = PaymobClient()

    intention = client.create_payment_intention(
        **intention_data,
    )

    if intention.intention_id:
        payment_attempt.paymob_intention_id = intention.intention_id

    payment_attempt.paymob_client_secret = intention.client_secret
    payment_attempt.save(
        update_fields=[
            "paymob_intention_id",
            "paymob_client_secret",
            "updated_at",
        ]
    )

    return intention


def _get_paymob_webhook_transaction(*, payload):
    return payload.get("obj", payload)


def _get_paymob_transaction_order(*, transaction_payload):
    order = transaction_payload.get("order", {})

    if isinstance(order, dict):
        return order

    return {
        "id": order,
    }


def _get_paymob_webhook_merchant_reference(*, transaction_payload):
    order = _get_paymob_transaction_order(
        transaction_payload=transaction_payload,
    )

    return (
        order.get("merchant_order_id")
        or order.get("special_reference")
        or transaction_payload.get("merchant_order_id")
        or transaction_payload.get("special_reference")
        or ""
    )


def _get_paymob_webhook_provider_reference(*, transaction_payload):
    order = _get_paymob_transaction_order(
        transaction_payload=transaction_payload,
    )

    order_id = order.get("id")

    if order_id is None:
        return ""

    return str(order_id)


def _is_paymob_successful_transaction(*, transaction_payload):
    return (
        transaction_payload.get("success") is True
        and transaction_payload.get("pending") is False
        and transaction_payload.get("is_refunded") is not True
        and transaction_payload.get("is_voided") is not True
    )


def _is_paymob_failed_transaction(*, transaction_payload):
    return (
        transaction_payload.get("success") is False
        and transaction_payload.get("pending") is False
    )


def _validate_paymob_webhook_amount(
    *,
    payment_attempt,
    transaction_payload,
):
    if int(transaction_payload["amount_cents"]) != payment_attempt.amount_cents:
        raise ValidationError(
            {
                "amount_cents":
                    "Paymob webhook amount does not match the payment attempt."
            }
        )


def _validate_paymob_webhook_integration(*, transaction_payload):
    webhook_integration_id = transaction_payload.get("integration_id")
    configured_integration_id = settings.PAYMOB_INTEGRATION_ID

    if (
        not webhook_integration_id
        or not configured_integration_id
        or int(webhook_integration_id) != int(configured_integration_id)
    ):
        raise ValidationError(
            {
                "integration_id":
                    "Paymob webhook integration does not match settings."
            }
        )


def process_paymob_transaction_webhook(*, payload):
    transaction_payload = _get_paymob_webhook_transaction(
        payload=payload,
    )

    merchant_reference = _get_paymob_webhook_merchant_reference(
        transaction_payload=transaction_payload,
    )

    if not merchant_reference:
        raise ValidationError(
            {
                "merchant_reference":
                    "Paymob webhook did not include a merchant reference."
            }
        )

    payment_attempt = PaymentAttempt.objects.get(
        merchant_reference=merchant_reference,
    )

    _validate_paymob_webhook_amount(
        payment_attempt=payment_attempt,
        transaction_payload=transaction_payload,
    )
    _validate_paymob_webhook_integration(
        transaction_payload=transaction_payload,
    )

    audit_metadata = {
        "paymob_transaction_id": str(
            transaction_payload.get("id", "")
        ),
        "merchant_reference": merchant_reference,
        "amount_cents": transaction_payload.get("amount_cents"),
        "success": transaction_payload.get("success"),
        "pending": transaction_payload.get("pending"),
    }

    if not _is_paymob_successful_transaction(
        transaction_payload=transaction_payload,
    ):
        if _is_paymob_failed_transaction(
            transaction_payload=transaction_payload,
        ):
            failed_attempt = mark_payment_attempt_failed(
                payment_attempt=payment_attempt,
            )
            record_audit_log(
                action="paymob.webhook.failed",
                target=failed_attempt,
                metadata=audit_metadata,
            )

            return {
                "processed": True,
                "payment_attempt": failed_attempt,
                "order": None,
            }

        record_audit_log(
            action="paymob.webhook.ignored",
            target=payment_attempt,
            metadata=audit_metadata,
        )

        return {
            "processed": False,
            "payment_attempt": payment_attempt,
            "order": None,
        }

    order = finalize_successful_payment(
        payment_attempt=payment_attempt,
        paymob_transaction_id=str(transaction_payload["id"]),
        provider_reference=_get_paymob_webhook_provider_reference(
            transaction_payload=transaction_payload,
        ),
    )
    record_audit_log(
        action="paymob.webhook.success",
        target=payment_attempt,
        metadata={
            **audit_metadata,
            "order_id": order.id if order else None,
            "compensation_status": payment_attempt.compensation_status,
        },
    )

    return {
        "processed": True,
        "payment_attempt": payment_attempt,
        "order": order,
    }


def start_payment_attempt(
        *,
        reservation,
        customer,
        idempotency_key,
):
    _validate_payment_customer(
        reservation=reservation,
        customer=customer,
    )

    _validate_idempotency_key(
        idempotency_key=idempotency_key,
    )

    amount_cents = _calculate_payment_amount(
        reservation=reservation,
    )

    existing_attempt = _get_existing_idempotent_payment_attempt(
        reservation=reservation,
        idempotency_key=idempotency_key,
        amount_cents=amount_cents,
    )

    if existing_attempt is not None:
        return existing_attempt

    with transaction.atomic():
        locked_ticket_type = (
            TicketType.objects
            .select_for_update()
            .get(pk=reservation.ticket_type_id)
        )

        locked_reservation = (
            Reservation.objects
            .select_for_update()
            .select_related("ticket_type")
            .get(pk=reservation.pk)
        )

        _validate_payment_reservation_status(
            reservation=locked_reservation,
        )

        _validate_payment_reservation_not_expired(
            reservation=locked_reservation,
        )

        if PaymentAttempt.objects.filter(
                reservation=locked_reservation,
                status=PaymentAttempt.Status.PENDING,
        ).exists():
            raise ValidationError(
                {
                    "payment":
                        "A payment attempt is already pending for this reservation."
                }
            )

        payment_attempt = PaymentAttempt.objects.create(
            reservation=locked_reservation,
            idempotency_key=idempotency_key,
            merchant_reference=_generate_merchant_reference(),
            amount_cents=amount_cents,
            status=PaymentAttempt.Status.PENDING,
        )

    record_audit_log(
        actor=customer,
        action="payment.attempt.started",
        target=payment_attempt,
        metadata={
            "reservation_id": payment_attempt.reservation_id,
            "amount_cents": payment_attempt.amount_cents,
            "merchant_reference": payment_attempt.merchant_reference,
        },
    )

    return payment_attempt


def mark_payment_attempt_failed(
        *,
        payment_attempt,
):
    with transaction.atomic():
        locked_attempt = (
            PaymentAttempt.objects
            .select_for_update()
            .get(pk=payment_attempt.pk)
        )

        if locked_attempt.status == PaymentAttempt.Status.FAILED:
            return locked_attempt

        if locked_attempt.status != PaymentAttempt.Status.PENDING:
            raise ValidationError(
                {
                    "payment":
                        "Only pending payment attempts can be marked as failed."
                }
            )

        locked_attempt.status = PaymentAttempt.Status.FAILED

        locked_attempt.save(
            update_fields=[
                "status",
                "updated_at",
            ]
        )

        failed_attempt = locked_attempt

    try:
        send_payment_failed_email(payment_attempt=failed_attempt)
    except Exception:
        pass

    return failed_attempt


def _validate_payment_attempt_can_succeed(payment_attempt):
    if payment_attempt.status != PaymentAttempt.Status.PENDING:
        raise ValidationError(
            "Only a pending payment attempt can be marked successful."
        )


def _confirm_reservation_inventory(
        *,
        reservation,
        ticket_type,
):
    _validate_payment_reservation_status(
        reservation=reservation
    )

    _validate_payment_reservation_not_expired(
        reservation=reservation
    )

    if ticket_type.held_quantity < reservation.quantity:
        raise ValidationError(
            "Ticket inventory is inconsistent with the reservation."
        )

    ticket_type.held_quantity -= reservation.quantity
    ticket_type.sold_quantity += reservation.quantity

    ticket_type.save(
        update_fields=[
            "held_quantity",
            "sold_quantity",
            "updated_at",
        ]
    )

    reservation.status = Reservation.Status.CONFIRMED

    reservation.save(
        update_fields=[
            "status",
            "updated_at",
        ]
    )
def _mark_payment_attempt_successful(
    *,
    payment_attempt,
    paymob_transaction_id,
    provider_reference="",
):
    _validate_payment_attempt_can_succeed(
        payment_attempt
    )

    payment_attempt.status = (
        PaymentAttempt.Status.SUCCESSFUL
    )

    payment_attempt.paymob_transaction_id = (
        paymob_transaction_id
    )

    payment_attempt.provider_reference = (
        provider_reference
    )

    payment_attempt.save(
        update_fields=[
            "status",
            "paymob_transaction_id",
            "provider_reference",
            "updated_at",
        ]
    )
def _lock_payment_success_rows(
    *,
    payment_attempt,
):
    reservation_id = payment_attempt.reservation_id
    ticket_type_id = payment_attempt.reservation.ticket_type_id

    ticket_type = (
        TicketType.objects
        .select_for_update()
        .get(pk=ticket_type_id)
    )

    reservation = (
        Reservation.objects
        .select_for_update()
        .select_related("ticket_type")
        .get(pk=reservation_id)
    )

    locked_payment_attempt = (
        PaymentAttempt.objects
        .select_for_update()
        .get(pk=payment_attempt.pk)
    )

    return (
        ticket_type,
        reservation,
        locked_payment_attempt,
    )
def finalize_successful_payment(
    *,
    payment_attempt,
    paymob_transaction_id,
    provider_reference="",
):
    with transaction.atomic():
        (
            ticket_type,
            reservation,
            locked_payment_attempt,
        ) = _lock_payment_success_rows(
            payment_attempt=payment_attempt,
        )

        if (
            locked_payment_attempt.status
            == PaymentAttempt.Status.SUCCESSFUL
        ):
            if (
                locked_payment_attempt.paymob_transaction_id
                != paymob_transaction_id
            ):
                raise ValidationError(
                    "Payment attempt was already completed "
                    "with a different Paymob transaction."
                )

            return locked_payment_attempt.order

        _validate_payment_attempt_can_succeed(
            locked_payment_attempt
        )

        _confirm_reservation_inventory(
            reservation=reservation,
            ticket_type=ticket_type,
        )

        _mark_payment_attempt_successful(
            payment_attempt=locked_payment_attempt,
            paymob_transaction_id=paymob_transaction_id,
            provider_reference=provider_reference,
        )

        order = _create_order_for_successful_payment(
            reservation=reservation,
            payment_attempt=locked_payment_attempt,
        )

        return order


def simulate_successful_paymob_payment(*, payment_attempt):
    if not settings.PAYMOB_SIMULATION_MODE:
        raise ValidationError(
            {"payment": "Paymob simulation mode is disabled."}
        )

    if not payment_attempt.paymob_client_secret:
        raise ValidationError(
            {
                "payment":
                    "Create a simulated Paymob checkout before simulating success."
            }
        )

    return finalize_successful_payment(
        payment_attempt=payment_attempt,
        paymob_transaction_id=(
            f"simulated-txn-{payment_attempt.merchant_reference}"
        ),
        provider_reference="simulated-paymob-success",
    )
def _mark_payment_compensation_required(
    *,
    payment_attempt,
):
    if (
        payment_attempt.status
        != PaymentAttempt.Status.SUCCESSFUL
    ):
        raise ValidationError(
            "Compensation can only be required "
            "for a successful payment."
        )

    payment_attempt.compensation_status = (
        PaymentAttempt.CompensationStatus.REQUIRED
    )

    payment_attempt.save(
        update_fields=[
            "compensation_status",
            "updated_at",
        ]
    )
def _payment_success_requires_compensation(
    *,
    reservation,
):
    if reservation.status in (
        Reservation.Status.CANCELLED,
        Reservation.Status.EXPIRED,
    ):
        return True

    if (
        reservation.status == Reservation.Status.ACTIVE
        and reservation.expires_at <= timezone.now()
    ):
        return True

    return False

def _expire_reservation_for_late_payment_success(
    *,
    reservation,
    ticket_type,
):
    if reservation.status != Reservation.Status.ACTIVE:
        return

    if reservation.expires_at > timezone.now():
        return

    if ticket_type.held_quantity < reservation.quantity:
        raise ValidationError(
            "Ticket inventory is inconsistent with the reservation."
        )

    ticket_type.held_quantity -= reservation.quantity

    ticket_type.save(
        update_fields=[
            "held_quantity",
            "updated_at",
        ]
    )

    reservation.status = Reservation.Status.EXPIRED

    reservation.save(
        update_fields=[
            "status",
            "updated_at",
        ]
    )
def finalize_successful_payment(
    *,
    payment_attempt,
    paymob_transaction_id,
    provider_reference="",
):
    with transaction.atomic():
        (
            ticket_type,
            reservation,
            locked_payment_attempt,
        ) = _lock_payment_success_rows(
            payment_attempt=payment_attempt,
        )

        if (
            locked_payment_attempt.status
            == PaymentAttempt.Status.SUCCESSFUL
        ):
            if (
                locked_payment_attempt.paymob_transaction_id
                != paymob_transaction_id
            ):
                raise ValidationError(
                    "Payment attempt was already completed "
                    "with a different Paymob transaction."
                )

            if (
                locked_payment_attempt.compensation_status
                != PaymentAttempt.CompensationStatus.NONE
            ):
                return None

            return locked_payment_attempt.order

        _validate_payment_attempt_can_succeed(
            locked_payment_attempt
        )

        if _payment_success_requires_compensation(
            reservation=reservation,
        ):
            _expire_reservation_for_late_payment_success(
                reservation=reservation,
                ticket_type=ticket_type,
            )

            _mark_payment_attempt_successful(
                payment_attempt=locked_payment_attempt,
                paymob_transaction_id=paymob_transaction_id,
                provider_reference=provider_reference,
            )

            _mark_payment_compensation_required(
                payment_attempt=locked_payment_attempt,
            )

            return None

        _confirm_reservation_inventory(
            reservation=reservation,
            ticket_type=ticket_type,
        )

        _mark_payment_attempt_successful(
            payment_attempt=locked_payment_attempt,
            paymob_transaction_id=paymob_transaction_id,
            provider_reference=provider_reference,
        )

        order = _create_order_for_successful_payment(
            reservation=reservation,
            payment_attempt=locked_payment_attempt,
        )

        return order
