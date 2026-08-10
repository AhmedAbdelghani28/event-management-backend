from django.conf import settings
from django.db import models

from apps.events.models import TicketType


class Reservation(models.Model):
    class Status(models.TextChoices):
        ACTIVE = "ACTIVE", "Active"
        CANCELLED = "CANCELLED", "Cancelled"
        EXPIRED = "EXPIRED", "Expired"
        CONFIRMED = "CONFIRMED", "Confirmed"

    customer = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.PROTECT,
        related_name="reservations",
    )

    ticket_type = models.ForeignKey(
        TicketType,
        on_delete=models.PROTECT,
        related_name="reservations",
    )

    quantity = models.IntegerField()

    status = models.CharField(
        max_length=20,
        choices=Status.choices,
        default=Status.ACTIVE,
    )

    expires_at = models.DateTimeField()

    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        constraints = [
            models.CheckConstraint(
                condition=models.Q(quantity__gt=0),
                name="reservation_quantity_positive",
            ),
        ]

        indexes = [
            models.Index(
                fields=["status", "expires_at"],
                name="reservation_status_exp_idx",
            ),
            models.Index(
                fields=["ticket_type", "status", "expires_at"],
                name="reservation_tt_status_exp_idx",
            ),
        ]