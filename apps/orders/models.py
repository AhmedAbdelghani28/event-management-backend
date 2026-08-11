from django.db import models
from apps.events.models import TicketType
from apps.payments.models import PaymentAttempt
from apps.reservations.models import Reservation


class Order(models.Model):
    class Status(models.TextChoices):
        CONFIRMED = "CONFIRMED", "Confirmed"
        REFUNDED = "REFUNDED", "Refunded"

    reservation = models.OneToOneField(
        Reservation,
        on_delete=models.PROTECT,
        related_name="order",
    )

    payment_attempt = models.OneToOneField(
        PaymentAttempt,
        on_delete=models.PROTECT,
        related_name="order",
    )

    status = models.CharField(
        max_length=20,
        choices=Status.choices,
        default=Status.CONFIRMED,
    )

    gross_amount_cents = models.IntegerField()
    platform_fee_cents = models.IntegerField()
    organizer_net_cents = models.IntegerField()

    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        constraints = [
            models.CheckConstraint(
                condition=models.Q(gross_amount_cents__gt=0),
                name="order_gross_amount_positive",
            ),
            models.CheckConstraint(
                condition=models.Q(platform_fee_cents__gte=0),
                name="order_platform_fee_non_negative",
            ),
            models.CheckConstraint(
                condition=models.Q(organizer_net_cents__gte=0),
                name="order_organizer_net_non_negative",
            ),
            models.CheckConstraint(
                condition=models.Q(
                    gross_amount_cents=(
                            models.F("platform_fee_cents")
                            + models.F("organizer_net_cents")
                    )
                ),
                name="order_amounts_balance",
            ),
        ]
class Ticket(models.Model):
    class Status(models.TextChoices):
        ACTIVE = "ACTIVE", "Active"
        CANCELLED = "CANCELLED", "Cancelled"

    order = models.ForeignKey(
        Order,
        on_delete=models.PROTECT,
        related_name="tickets",
    )

    ticket_type = models.ForeignKey(
        TicketType,
        on_delete=models.PROTECT,
        related_name="tickets",
    )

    code = models.CharField(
        max_length=255,
        unique=True,
    )

    status = models.CharField(
        max_length=20,
        choices=Status.choices,
        default=Status.ACTIVE,
    )

    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)