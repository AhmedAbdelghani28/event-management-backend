from datetime import timedelta

from django.core.exceptions import ValidationError
from django.db import transaction
from django.utils import timezone

from apps.events.models import Event, TicketType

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
        return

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

    return reservation