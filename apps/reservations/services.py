from datetime import timedelta

from django.core.exceptions import ValidationError
from django.db import transaction
from django.utils import timezone

from apps.audit.services import record_audit_log
from apps.events.models import Event, TicketType
from apps.notifications.services import send_reservation_expired_email

from .models import Reservation


def _expire_reservations_for_ticket_type_locked(
    *,
    ticket_type,
    now,
):
    expired_reservations = list(
        Reservation.objects
        .select_for_update()
        .filter(
            ticket_type=ticket_type,
            status=Reservation.Status.ACTIVE,
            expires_at__lte=now,
        )
    )

    if not expired_reservations:
        return []

    released_quantity = sum(
        expired_reservation.quantity
        for expired_reservation in expired_reservations
    )

    Reservation.objects.filter(
        pk__in=[
            expired_reservation.pk
            for expired_reservation in expired_reservations
        ]
    ).update(
        status=Reservation.Status.EXPIRED,
        updated_at=now,
    )

    ticket_type.held_quantity -= released_quantity

    ticket_type.save(
        update_fields=[
            "held_quantity",
            "updated_at",
        ]
    )
    return expired_reservations


def create_reservation(
    *,
    customer,
    ticket_type,
    quantity,
):
    if customer.role != customer.Role.CUSTOMER:
        raise ValidationError(
            {"customer": "Only customers can create reservations."}
        )

    if quantity <= 0:
        raise ValidationError(
            {"quantity": "Reservation quantity must be greater than zero."}
        )

    insufficient_inventory = False
    reservation = None

    with transaction.atomic():
        locked_ticket_type = (
            TicketType.objects
            .select_for_update()
            .select_related("event")
            .get(pk=ticket_type.pk)
        )

        now = timezone.now()

        if locked_ticket_type.event.status != Event.Status.PUBLISHED:
            raise ValidationError(
                {
                    "event":
                    "Reservations can only be created for published events."
                }
            )

        if locked_ticket_type.event.starts_at <= now:
            raise ValidationError(
                {
                    "event":
                    "Reservations cannot be created after the event has started."
                }
            )

        _expire_reservations_for_ticket_type_locked(
            ticket_type=locked_ticket_type,
            now=now,
        )

        if quantity > locked_ticket_type.available_quantity:
            insufficient_inventory = True

        else:
            locked_ticket_type.held_quantity += quantity

            locked_ticket_type.save(
                update_fields=[
                    "held_quantity",
                    "updated_at",
                ]
            )

            reservation = Reservation.objects.create(
                customer=customer,
                ticket_type=locked_ticket_type,
                quantity=quantity,
                expires_at=now + timedelta(
                    minutes=locked_ticket_type.hold_duration_minutes
                ),
            )

    if insufficient_inventory:
        raise ValidationError(
            {"quantity": "Not enough tickets are available."}
        )

    record_audit_log(
        actor=customer,
        action="reservation.created",
        target=reservation,
        metadata={
            "ticket_type_id": reservation.ticket_type_id,
            "event_id": reservation.ticket_type.event_id,
            "quantity": reservation.quantity,
            "expires_at": reservation.expires_at.isoformat(),
        },
    )

    return reservation
def cancel_reservation(
    *,
    reservation,
    customer,
):
    if customer.role != customer.Role.CUSTOMER:
        raise ValidationError(
            {"customer": "Only customers can cancel reservations."}
        )

    reservation_expired = False
    cancelled_reservation = None

    with transaction.atomic():
        locked_ticket_type = (
            TicketType.objects
            .select_for_update()
            .get(pk=reservation.ticket_type_id)
        )

        locked_reservation = (
            Reservation.objects
            .select_for_update()
            .get(pk=reservation.pk)
        )

        if locked_reservation.customer_id != customer.id:
            raise ValidationError(
                {
                    "reservation":
                    "You cannot cancel another customer's reservation."
                }
            )

        if locked_reservation.status != Reservation.Status.ACTIVE:
            raise ValidationError(
                {
                    "reservation":
                    "Only active reservations can be cancelled."
                }
            )

        now = timezone.now()

        _expire_reservations_for_ticket_type_locked(
            ticket_type=locked_ticket_type,
            now=now,
        )

        if locked_reservation.expires_at <= now:
            reservation_expired = True

        else:
            locked_reservation.status = Reservation.Status.CANCELLED

            locked_reservation.save(
                update_fields=[
                    "status",
                    "updated_at",
                ]
            )

            locked_ticket_type.held_quantity -= locked_reservation.quantity

            locked_ticket_type.save(
                update_fields=[
                    "held_quantity",
                    "updated_at",
                ]
            )

            cancelled_reservation = locked_reservation

    if reservation_expired:
        raise ValidationError(
            {
                "reservation":
                "Expired reservations cannot be cancelled."
            }
        )

    record_audit_log(
        actor=customer,
        action="reservation.cancelled",
        target=cancelled_reservation,
        metadata={
            "ticket_type_id": cancelled_reservation.ticket_type_id,
            "event_id": cancelled_reservation.ticket_type.event_id,
            "quantity": cancelled_reservation.quantity,
        },
    )

    return cancelled_reservation
def expire_reservations_for_ticket_type(
    *,
    ticket_type_id,
):
    with transaction.atomic():
        locked_ticket_type = (
            TicketType.objects
            .select_for_update()
            .get(pk=ticket_type_id)
        )

        now = timezone.now()

        expired_reservations = _expire_reservations_for_ticket_type_locked(
            ticket_type=locked_ticket_type,
            now=now,
        )

    for expired_reservation in expired_reservations:
        record_audit_log(
            actor=expired_reservation.customer,
            action="reservation.expired",
            target=expired_reservation,
            metadata={
                "ticket_type_id": expired_reservation.ticket_type_id,
                "event_id": expired_reservation.ticket_type.event_id,
                "quantity": expired_reservation.quantity,
            },
        )
        try:
            send_reservation_expired_email(
                reservation=expired_reservation,
            )
        except Exception:
            pass

    return len(expired_reservations)
