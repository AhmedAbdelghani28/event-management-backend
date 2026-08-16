from django.conf import settings
from django.core.mail import send_mail

from apps.audit.services import record_audit_log


def send_notification_email(
    *,
    subject,
    message,
    recipient_list,
):
    return send_mail(
        subject=subject,
        message=message,
        from_email=settings.DEFAULT_FROM_EMAIL,
        recipient_list=recipient_list,
        fail_silently=False,
    )


def send_order_confirmed_email(*, order):
    reservation = order.reservation
    customer = reservation.customer
    event = reservation.ticket_type.event

    if not customer.email:
        record_audit_log(
            actor=customer,
            action="notification.order_confirmation.skipped",
            target=order,
            metadata={
                "reason": "missing_customer_email",
            },
        )
        return 0

    sent_count = send_notification_email(
        subject=f"Order confirmed: {event.title}",
        message=(
            f"Your order #{order.id} is confirmed for {event.title}.\n"
            f"Tickets: {reservation.quantity}\n"
            f"Total paid: {order.gross_amount_cents} cents"
        ),
        recipient_list=[customer.email],
    )

    record_audit_log(
        actor=customer,
        action="notification.order_confirmation.sent",
        target=order,
        metadata={
            "recipient": customer.email,
            "sent_count": sent_count,
        },
    )

    return sent_count


def send_payment_failed_email(*, payment_attempt):
    reservation = payment_attempt.reservation
    customer = reservation.customer
    event = reservation.ticket_type.event

    if not customer.email:
        record_audit_log(
            actor=customer,
            action="notification.payment_failed.skipped",
            target=payment_attempt,
            metadata={
                "reason": "missing_customer_email",
            },
        )
        return 0

    sent_count = send_notification_email(
        subject=f"Payment failed: {event.title}",
        message=(
            f"Your payment for {event.title} failed.\n"
            f"Reservation #{reservation.id}\n"
            "Please try again while your reservation is still active."
        ),
        recipient_list=[customer.email],
    )

    record_audit_log(
        actor=customer,
        action="notification.payment_failed.sent",
        target=payment_attempt,
        metadata={
            "recipient": customer.email,
            "sent_count": sent_count,
        },
    )

    return sent_count


def send_reservation_expired_email(*, reservation):
    customer = reservation.customer
    event = reservation.ticket_type.event

    if not customer.email:
        record_audit_log(
            actor=customer,
            action="notification.reservation_expired.skipped",
            target=reservation,
            metadata={
                "reason": "missing_customer_email",
            },
        )
        return 0

    sent_count = send_notification_email(
        subject=f"Reservation expired: {event.title}",
        message=(
            f"Your reservation #{reservation.id} for {event.title} "
            "has expired.\n"
            "The held tickets have been released."
        ),
        recipient_list=[customer.email],
    )

    record_audit_log(
        actor=customer,
        action="notification.reservation_expired.sent",
        target=reservation,
        metadata={
            "recipient": customer.email,
            "sent_count": sent_count,
        },
    )

    return sent_count
