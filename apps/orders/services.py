from uuid import uuid4
from django.conf import settings
from .models import Order, Ticket
from apps.reconciliation.models import Reconciliation
def calculate_order_amounts(
    *,
    gross_amount_cents,
):
    platform_fee_cents = min(
        settings.PLATFORM_FEE_CENTS,
        gross_amount_cents,
    )

    organizer_net_cents = (
        gross_amount_cents
        - platform_fee_cents
    )

    return {
        "gross_amount_cents": gross_amount_cents,
        "platform_fee_cents": platform_fee_cents,
        "organizer_net_cents": organizer_net_cents,
    }
def _create_order_for_successful_payment(
    *,
    reservation,
    payment_attempt,
):
    amounts = calculate_order_amounts(
        gross_amount_cents=payment_attempt.amount_cents,
    )

    order = Order.objects.create(
        reservation=reservation,
        payment_attempt=payment_attempt,
        status=Order.Status.CONFIRMED,
        **amounts,
    )

    tickets = [
        Ticket(
            order=order,
            ticket_type=reservation.ticket_type,
            code=_generate_ticket_code(),
            status=Ticket.Status.ACTIVE,
        )
        for _ in range(reservation.quantity)
    ]

    Ticket.objects.bulk_create(tickets)

    Reconciliation.objects.create(
        order=order,
        status=Reconciliation.Status.NOT_RECONCILED,
    )

    return order
def _generate_ticket_code():
    return f"ticket_{uuid4().hex}"