from celery import shared_task
from django.utils import timezone

from .models import Reservation
from .services import expire_reservations_for_ticket_type


@shared_task
def expire_due_reservations():
    now = timezone.now()

    ticket_type_ids = list(
        Reservation.objects
        .filter(
            status=Reservation.Status.ACTIVE,
            expires_at__lte=now,
        )
        .values_list("ticket_type_id", flat=True)
        .distinct()
    )

    total_expired = 0

    for ticket_type_id in ticket_type_ids:
        total_expired += expire_reservations_for_ticket_type(
            ticket_type_id=ticket_type_id,
        )

    return total_expired