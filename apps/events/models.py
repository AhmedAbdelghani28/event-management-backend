from django.conf import settings
from django.db import models


class Event(models.Model):
    class Status(models.TextChoices):
        DRAFT = "DRAFT", "Draft"
        PUBLISHED = "PUBLISHED", "Published"

    organizer = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.PROTECT,
        related_name="events",
    )

    title = models.CharField(max_length=255)
    description = models.TextField(blank=True)

    status = models.CharField(
        max_length=20,
        choices=Status.choices,
        default=Status.DRAFT,
    )

    starts_at = models.DateTimeField()
    ends_at = models.DateTimeField()

    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        constraints = [
            models.CheckConstraint(
                condition=models.Q(
                    ends_at__gt=models.F("starts_at")
                ),
                name="event_ends_after_starts",
            ),
        ]


class TicketType(models.Model):
    event = models.ForeignKey(
        Event,
        on_delete=models.CASCADE,
        related_name="ticket_types",
    )

    name = models.CharField(max_length=255)

    price_cents = models.IntegerField()

    total_quantity = models.IntegerField()

    held_quantity = models.IntegerField(default=0)

    sold_quantity = models.IntegerField(default=0)

    hold_duration_minutes = models.IntegerField(default=10)

    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    @property
    def available_quantity(self):
        return (
                self.total_quantity
                - self.held_quantity
                - self.sold_quantity
        )

    class Meta:
        constraints = [
            models.CheckConstraint(
                condition=models.Q(price_cents__gte=0),
                name="ticket_type_price_non_negative",
            ),
            models.CheckConstraint(
                condition=models.Q(total_quantity__gt=0),
                name="ticket_type_total_quantity_positive",
            ),
            models.CheckConstraint(
                condition=models.Q(held_quantity__gte=0),
                name="ticket_type_held_quantity_non_negative",
            ),
            models.CheckConstraint(
                condition=models.Q(sold_quantity__gte=0),
                name="ticket_type_sold_quantity_non_negative",
            ),
            models.CheckConstraint(
                condition=models.Q(
                    total_quantity__gte=
                    models.F("held_quantity") + models.F("sold_quantity")
                ),
                name="ticket_type_inventory_within_total",
            ),
            models.CheckConstraint(
                condition=models.Q(hold_duration_minutes__gt=0),
                name="ticket_type_hold_duration_positive",
            ),
        ]
