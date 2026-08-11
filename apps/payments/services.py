from django.core.exceptions import ValidationError
from django.utils import timezone
from .models import PaymentAttempt
from uuid import uuid4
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