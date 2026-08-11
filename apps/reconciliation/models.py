from django.db import models

from apps.orders.models import Order


class Reconciliation(models.Model):
    class Status(models.TextChoices):
        NOT_RECONCILED = "NOT_RECONCILED", "Not Reconciled"
        RECONCILED = "RECONCILED", "Reconciled"
        MISMATCH = "MISMATCH", "Mismatch"

    order = models.OneToOneField(
        Order,
        on_delete=models.PROTECT,
        related_name="reconciliation",
    )

    status = models.CharField(
        max_length=20,
        choices=Status.choices,
        default=Status.NOT_RECONCILED,
    )

    provider_transaction_id = models.CharField(
        max_length=255,
        blank=True,
    )

    provider_amount_cents = models.IntegerField(
        null=True,
        blank=True,
    )

    last_checked_at = models.DateTimeField(
        null=True,
        blank=True,
    )

    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        constraints = [
            models.CheckConstraint(
                condition=(
                        models.Q(provider_amount_cents__isnull=True)
                        | models.Q(provider_amount_cents__gte=0)
                ),
                name="reconciliation_provider_amount_non_negative",
            ),
        ]