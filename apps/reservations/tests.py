from datetime import timedelta

from django.contrib.auth import get_user_model
from django.db import IntegrityError, transaction
from django.test import TestCase
from django.utils import timezone
from apps.events.services import create_event, create_ticket_type
from apps.events.models import Event, TicketType

from .models import Reservation
from django.core.exceptions import ValidationError

from .services import create_reservation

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


class ReservationServiceTests(TestCase):
    def test_organizer_cannot_create_reservation(self):
        organizer = User.objects.create_user(
            username="reservationroleorganizer",
            role=User.Role.ORGANIZER,
        )

        now = timezone.now()

        event = Event.objects.create(
            organizer=organizer,
            title="Reservation Role Test",
            starts_at=now + timedelta(days=1),
            ends_at=now + timedelta(days=1, hours=2),
        )

        ticket_type = TicketType.objects.create(
            event=event,
            name="General Admission",
            price_cents=2500,
            total_quantity=100,
        )

        with self.assertRaises(ValidationError):
            create_reservation(
                customer=organizer,
                ticket_type=ticket_type,
                quantity=2,
                expires_at=now + timedelta(minutes=10),
            )

    def test_create_reservation_rejects_non_positive_quantity(self):
        organizer = User.objects.create_user(
            username="reservationquantityorganizer2",
            role=User.Role.ORGANIZER,
        )

        customer = User.objects.create_user(
            username="reservationquantitycustomer2",
            role=User.Role.CUSTOMER,
        )

        now = timezone.now()

        event = Event.objects.create(
            organizer=organizer,
            title="Reservation Quantity Service Test",
            starts_at=now + timedelta(days=1),
            ends_at=now + timedelta(days=1, hours=2),
        )

        ticket_type = TicketType.objects.create(
            event=event,
            name="General Admission",
            price_cents=2500,
            total_quantity=100,
        )

        with self.assertRaises(ValidationError):
            create_reservation(
                customer=customer,
                ticket_type=ticket_type,
                quantity=0,
                expires_at=now + timedelta(minutes=10),
            )

    def test_create_reservation_rejects_draft_event(self):
        organizer = User.objects.create_user(
            username="draftreservationorganizer",
            role=User.Role.ORGANIZER,
        )

        customer = User.objects.create_user(
            username="draftreservationcustomer",
            role=User.Role.CUSTOMER,
        )

        now = timezone.now()

        event = create_event(
            organizer=organizer,
            title="Draft Event",
            starts_at=now + timedelta(days=1),
            ends_at=now + timedelta(days=1, hours=2),
        )

        ticket_type = create_ticket_type(
            event=event,
            organizer=organizer,
            name="General Admission",
            price_cents=2500,
            total_quantity=100,
        )

        with self.assertRaises(ValidationError):
            create_reservation(
                customer=customer,
                ticket_type=ticket_type,
                quantity=2,
                expires_at=now + timedelta(minutes=10),
            )

    def test_create_reservation_rejects_started_event(self):
        organizer = User.objects.create_user(
            username="startedreservationorganizer",
            role=User.Role.ORGANIZER,
        )

        customer = User.objects.create_user(
            username="startedreservationcustomer",
            role=User.Role.CUSTOMER,
        )

        now = timezone.now()

        event = Event.objects.create(
            organizer=organizer,
            title="Started Event",
            status=Event.Status.PUBLISHED,
            starts_at=now - timedelta(hours=1),
            ends_at=now + timedelta(hours=2),
        )

        ticket_type = TicketType.objects.create(
            event=event,
            name="General Admission",
            price_cents=2500,
            total_quantity=100,
        )

        with self.assertRaises(ValidationError):
            create_reservation(
                customer=customer,
                ticket_type=ticket_type,
                quantity=2,
                expires_at=now + timedelta(minutes=10),
            )
