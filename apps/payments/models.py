from django.db import models

from apps.reservations.models import Reservation


class PaymentAttempt(models.Model):
    class Status(models.TextChoices):
        PENDING = "PENDING", "Pending"
        SUCCESSFUL = "SUCCESSFUL", "Successful"
        FAILED = "FAILED", "Failed"

    class CompensationStatus(models.TextChoices):
        NONE = "NONE", "None"
        REQUIRED = "REQUIRED", "Required"
        COMPLETED = "COMPLETED", "Completed"

    reservation = models.ForeignKey(
        Reservation,
        on_delete=models.PROTECT,
        related_name="payment_attempts",
    )

    idempotency_key = models.CharField(
        max_length=255,
        unique=True,
    )

    merchant_reference = models.CharField(
        max_length=255,
        unique=True,
    )

    amount_cents = models.IntegerField()

    status = models.CharField(
        max_length=20,
        choices=Status.choices,
        default=Status.PENDING,
    )

    paymob_intention_id = models.CharField(
        max_length=255,
        blank=True,
    )

    paymob_client_secret = models.CharField(
        max_length=255,
        blank=True,
    )

    paymob_transaction_id = models.CharField(
        max_length=255,
        null=True,
        blank=True,
        unique=True,
    )

    provider_reference = models.CharField(
        max_length=255,
        blank=True,
    )

    compensation_status = models.CharField(
        max_length=20,
        choices=CompensationStatus.choices,
        default=CompensationStatus.NONE,
    )

    compensated_at = models.DateTimeField(
        null=True,
        blank=True,
    )

    compensation_reference = models.CharField(
        max_length=255,
        blank=True,
    )

    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        constraints = [
            models.CheckConstraint(
                condition=models.Q(amount_cents__gt=0),
                name="payment_attempt_amount_positive",
            ),
            models.UniqueConstraint(
                fields=["reservation"],
                condition=models.Q(status="PENDING"),
                name="payment_attempt_one_pending_per_reservation",
            ),
        ]
