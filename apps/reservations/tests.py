from datetime import timedelta

from django.contrib.auth import get_user_model
from django.db import IntegrityError, transaction
from django.test import TestCase
from django.utils import timezone

from apps.events.models import Event, TicketType

from .models import Reservation


User = get_user_model()


class ReservationModelTests(TestCase):
    def test_reservation_quantity_must_be_positive(self):
        organizer = User.objects.create_user(
            username="reservationquantityorganizer",
            role=User.Role.ORGANIZER,
        )

        customer = User.objects.create_user(
            username="reservationquantitycustomer",
            role=User.Role.CUSTOMER,
        )

        now = timezone.now()

        event = Event.objects.create(
            organizer=organizer,
            title="Reservation Quantity Test",
            starts_at=now + timedelta(days=1),
            ends_at=now + timedelta(days=1, hours=2),
        )

        ticket_type = TicketType.objects.create(
            event=event,
            name="General Admission",
            price_cents=2500,
            total_quantity=100,
        )

        with self.assertRaises(IntegrityError):
            with transaction.atomic():
                Reservation.objects.create(
                    customer=customer,
                    ticket_type=ticket_type,
                    quantity=0,
                    expires_at=now + timedelta(minutes=10),
                )