from django.core.exceptions import ValidationError
from apps.events.models import Event
from .models import Reservation
from django.utils import timezone
from datetime import timedelta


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
    if ticket_type.event.status != Event.Status.PUBLISHED:
        raise ValidationError(
            {"event": "Reservations can only be created for published events."}
        )
    if ticket_type.event.starts_at <= timezone.now():
        raise ValidationError(
            {"event": "Reservations cannot be created after the event has started."}
        )

    return Reservation.objects.create(
        customer=customer,
        ticket_type=ticket_type,
        quantity=quantity,
        expires_at=timezone.now()
                   + timedelta(minutes=ticket_type.hold_duration_minutes),
    )
