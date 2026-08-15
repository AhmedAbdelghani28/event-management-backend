from uuid import uuid4
from django.conf import settings
from django.db.models import Count, Sum
from .models import Order, Ticket
from apps.audit.services import record_audit_log
from apps.notifications.services import send_order_confirmed_email
from apps.reconciliation.models import Reconciliation


def _money_sum(value):
    return value or 0


def _get_organizer_orders(
    *,
    organizer,
    created_at_from=None,
    created_at_to=None,
    event_id=None,
):
    orders = Order.objects.filter(
        reservation__ticket_type__event__organizer=organizer,
    )

    if created_at_from:
        orders = orders.filter(created_at__gte=created_at_from)

    if created_at_to:
        orders = orders.filter(created_at__lte=created_at_to)

    if event_id:
        orders = orders.filter(
            reservation__ticket_type__event_id=event_id,
        )

    return orders


def get_organizer_order_summary(
    *,
    organizer,
    created_at_from=None,
    created_at_to=None,
    event_id=None,
):
    organizer_orders = _get_organizer_orders(
        organizer=organizer,
        created_at_from=created_at_from,
        created_at_to=created_at_to,
        event_id=event_id,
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


def get_organizer_order_details(
    *,
    organizer,
    created_at_from=None,
    created_at_to=None,
    event_id=None,
):
    orders = (
        _get_organizer_orders(
            organizer=organizer,
            created_at_from=created_at_from,
            created_at_to=created_at_to,
            event_id=event_id,
        )
        .select_related(
            "reservation__customer",
            "reservation__ticket_type",
            "reservation__ticket_type__event",
            "payment_attempt",
        )
        .prefetch_related("tickets")
        .order_by("-created_at", "-id")
    )

    return [
        {
            "order_id": order.id,
            "order_status": order.status,
            "created_at": order.created_at,
            "event_id": order.reservation.ticket_type.event_id,
            "event_title": order.reservation.ticket_type.event.title,
            "ticket_type_id": order.reservation.ticket_type_id,
            "ticket_type_name": order.reservation.ticket_type.name,
            "customer_id": order.reservation.customer_id,
            "customer_username": order.reservation.customer.username,
            "quantity": order.reservation.quantity,
            "ticket_count": len(order.tickets.all()),
            "gross_amount_cents": order.gross_amount_cents,
            "platform_fee_cents": order.platform_fee_cents,
            "organizer_net_cents": order.organizer_net_cents,
            "payment_attempt_id": order.payment_attempt_id,
            "payment_status": order.payment_attempt.status,
            "merchant_reference": order.payment_attempt.merchant_reference,
        }
        for order in orders
    ]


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

    record_audit_log(
        actor=reservation.customer,
        action="order.created",
        target=order,
        metadata={
            "reservation_id": reservation.id,
            "payment_attempt_id": payment_attempt.id,
            "ticket_count": reservation.quantity,
            "gross_amount_cents": order.gross_amount_cents,
            "platform_fee_cents": order.platform_fee_cents,
            "organizer_net_cents": order.organizer_net_cents,
        },
    )

    try:
        send_order_confirmed_email(order=order)
    except Exception:
        pass

    return order
def _generate_ticket_code():
    return f"ticket_{uuid4().hex}"
