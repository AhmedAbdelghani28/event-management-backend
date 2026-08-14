from uuid import uuid4
from django.conf import settings
from django.db.models import Count, Sum
from .models import Order, Ticket
from apps.reconciliation.models import Reconciliation


def _money_sum(value):
    return value or 0


def get_organizer_order_summary(*, organizer):
    organizer_orders = Order.objects.filter(
        reservation__ticket_type__event__organizer=organizer,
    )

    summary = (
        organizer_orders
        .aggregate(
            order_count=Count("id"),
            gross_amount_cents=Sum("gross_amount_cents"),
            platform_fee_cents=Sum("platform_fee_cents"),
            organizer_net_cents=Sum("organizer_net_cents"),
        )
    )

    ticket_count = (
        Ticket.objects
        .filter(order__in=organizer_orders)
        .count()
    )

    return {
        "order_count": summary["order_count"],
        "ticket_count": ticket_count,
        "gross_amount_cents": _money_sum(
            summary["gross_amount_cents"],
        ),
        "platform_fee_cents": _money_sum(
            summary["platform_fee_cents"],
        ),
        "organizer_net_cents": _money_sum(
            summary["organizer_net_cents"],
        ),
    }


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
