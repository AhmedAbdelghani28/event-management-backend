from django.conf import settings
from django.core.mail import send_mail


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
        return 0

    return send_notification_email(
        subject=f"Order confirmed: {event.title}",
        message=(
            f"Your order #{order.id} is confirmed for {event.title}.\n"
            f"Tickets: {reservation.quantity}\n"
            f"Total paid: {order.gross_amount_cents} cents"
        ),
        recipient_list=[customer.email],
    )
