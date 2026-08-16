from datetime import timedelta
from .services import create_reservation, cancel_reservation
from django.contrib.auth import get_user_model
from django.core import mail
from django.core.exceptions import ValidationError
from django.db import IntegrityError, transaction
from django.test import TestCase, override_settings
from django.utils import timezone
from .tasks import expire_due_reservations
from apps.audit.models import AuditLog
from apps.events.models import Event, TicketType
from apps.events.services import create_event, create_ticket_type

from .models import Reservation
from .services import create_reservation

from .services import (
    cancel_reservation,
    create_reservation,
    expire_reservations_for_ticket_type,
)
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
            )

    def test_create_reservation_sets_expiration_from_hold_duration(self):
        organizer = User.objects.create_user(
            username="expirationorganizer",
            role=User.Role.ORGANIZER,
        )

        customer = User.objects.create_user(
            username="expirationcustomer",
            role=User.Role.CUSTOMER,
        )

        now = timezone.now()

        event = Event.objects.create(
            organizer=organizer,
            title="Expiration Test Event",
            status=Event.Status.PUBLISHED,
            starts_at=now + timedelta(days=1),
            ends_at=now + timedelta(days=1, hours=2),
        )

        ticket_type = TicketType.objects.create(
            event=event,
            name="General Admission",
            price_cents=2500,
            total_quantity=100,
            hold_duration_minutes=15,
        )

        before_creation = timezone.now()

        reservation = create_reservation(
            customer=customer,
            ticket_type=ticket_type,
            quantity=2,
        )

        after_creation = timezone.now()

        self.assertGreaterEqual(
            reservation.expires_at,
            before_creation + timedelta(minutes=15),
        )

        self.assertLessEqual(
            reservation.expires_at,
            after_creation + timedelta(minutes=15),
        )
        self.assertTrue(
            AuditLog.objects.filter(
                actor=customer,
                action="reservation.created",
                target_type="reservations.Reservation",
                target_id=str(reservation.id),
                metadata__quantity=2,
            ).exists()
        )

    def test_create_reservation_increases_held_quantity(self):
        organizer = User.objects.create_user(
            username="heldquantityorganizer",
            role=User.Role.ORGANIZER,
        )

        customer = User.objects.create_user(
            username="heldquantitycustomer",
            role=User.Role.CUSTOMER,
        )

        now = timezone.now()

        event = Event.objects.create(
            organizer=organizer,
            title="Held Quantity Test Event",
            status=Event.Status.PUBLISHED,
            starts_at=now + timedelta(days=1),
            ends_at=now + timedelta(days=1, hours=2),
        )

        ticket_type = TicketType.objects.create(
            event=event,
            name="General Admission",
            price_cents=2500,
            total_quantity=100,
        )

        create_reservation(
            customer=customer,
            ticket_type=ticket_type,
            quantity=3,
        )

        ticket_type.refresh_from_db()

        self.assertEqual(ticket_type.held_quantity, 3)
        self.assertEqual(ticket_type.available_quantity, 97)

    def test_create_reservation_rejects_insufficient_inventory(self):
        organizer = User.objects.create_user(
            username="inventoryorganizer",
            role=User.Role.ORGANIZER,
        )

        customer = User.objects.create_user(
            username="inventorycustomer",
            role=User.Role.CUSTOMER,
        )

        now = timezone.now()

        event = Event.objects.create(
            organizer=organizer,
            title="Inventory Test Event",
            status=Event.Status.PUBLISHED,
            starts_at=now + timedelta(days=1),
            ends_at=now + timedelta(days=1, hours=2),
        )

        ticket_type = TicketType.objects.create(
            event=event,
            name="General Admission",
            price_cents=2500,
            total_quantity=5,
        )

        with self.assertRaises(ValidationError):
            create_reservation(
                customer=customer,
                ticket_type=ticket_type,
                quantity=6,
            )

        ticket_type.refresh_from_db()

        self.assertEqual(ticket_type.held_quantity, 0)
        self.assertEqual(Reservation.objects.count(), 0)

    def test_create_reservation_releases_expired_holds(self):
        organizer = User.objects.create_user(
            username="expiredholdorganizer",
            role=User.Role.ORGANIZER,
        )

        customer = User.objects.create_user(
            username="expiredholdcustomer",
            role=User.Role.CUSTOMER,
        )

        now = timezone.now()

        event = Event.objects.create(
            organizer=organizer,
            title="Expired Hold Test Event",
            status=Event.Status.PUBLISHED,
            starts_at=now + timedelta(days=1),
            ends_at=now + timedelta(days=1, hours=2),
        )

        ticket_type = TicketType.objects.create(
            event=event,
            name="General Admission",
            price_cents=2500,
            total_quantity=5,
            held_quantity=5,
        )

        expired_reservation = Reservation.objects.create(
            customer=customer,
            ticket_type=ticket_type,
            quantity=5,
            status=Reservation.Status.ACTIVE,
            expires_at=now - timedelta(minutes=1),
        )

        new_reservation = create_reservation(
            customer=customer,
            ticket_type=ticket_type,
            quantity=1,
        )

        expired_reservation.refresh_from_db()
        ticket_type.refresh_from_db()

        self.assertEqual(
            expired_reservation.status,
            Reservation.Status.EXPIRED,
        )

        self.assertEqual(ticket_type.held_quantity, 1)

        self.assertEqual(
            new_reservation.status,
            Reservation.Status.ACTIVE,
        )

    def test_expired_holds_are_released_even_if_new_reservation_is_rejected(self):
        organizer = User.objects.create_user(
            username="expiredrejectorganizer",
            role=User.Role.ORGANIZER,
        )

        customer = User.objects.create_user(
            username="expiredrejectcustomer",
            role=User.Role.CUSTOMER,
        )

        now = timezone.now()

        event = Event.objects.create(
            organizer=organizer,
            title="Expired Hold Rejection Test",
            status=Event.Status.PUBLISHED,
            starts_at=now + timedelta(days=1),
            ends_at=now + timedelta(days=1, hours=2),
        )

        ticket_type = TicketType.objects.create(
            event=event,
            name="General Admission",
            price_cents=2500,
            total_quantity=10,
            held_quantity=10,
        )

        expired_reservation = Reservation.objects.create(
            customer=customer,
            ticket_type=ticket_type,
            quantity=4,
            status=Reservation.Status.ACTIVE,
            expires_at=now - timedelta(minutes=1),
        )

        with self.assertRaises(ValidationError):
            create_reservation(
                customer=customer,
                ticket_type=ticket_type,
                quantity=6,
            )

        expired_reservation.refresh_from_db()
        ticket_type.refresh_from_db()

        self.assertEqual(
            expired_reservation.status,
            Reservation.Status.EXPIRED,
        )

        self.assertEqual(ticket_type.held_quantity, 6)
class ReservationCancellationServiceTests(TestCase):
    def test_customer_cannot_cancel_another_customers_reservation(self):
        organizer = User.objects.create_user(
            username="cancelownerorganizer",
            role=User.Role.ORGANIZER,
        )

        owner = User.objects.create_user(
            username="cancelowner",
            role=User.Role.CUSTOMER,
        )

        other_customer = User.objects.create_user(
            username="cancelothercustomer",
            role=User.Role.CUSTOMER,
        )

        now = timezone.now()

        event = Event.objects.create(
            organizer=organizer,
            title="Cancellation Ownership Test",
            status=Event.Status.PUBLISHED,
            starts_at=now + timedelta(days=1),
            ends_at=now + timedelta(days=1, hours=2),
        )

        ticket_type = TicketType.objects.create(
            event=event,
            name="General Admission",
            price_cents=2500,
            total_quantity=100,
            held_quantity=1,
        )

        reservation = Reservation.objects.create(
            customer=owner,
            ticket_type=ticket_type,
            quantity=1,
            status=Reservation.Status.ACTIVE,
            expires_at=now + timedelta(minutes=10),
        )

        with self.assertRaises(ValidationError):
            cancel_reservation(
                reservation=reservation,
                customer=other_customer,
            )

    def test_organizer_cannot_cancel_reservation(self):
        organizer = User.objects.create_user(
            username="cancelroleorganizer",
            role=User.Role.ORGANIZER,
        )

        customer = User.objects.create_user(
            username="cancelrolecustomer",
            role=User.Role.CUSTOMER,
        )

        now = timezone.now()

        event = Event.objects.create(
            organizer=organizer,
            title="Cancellation Role Test",
            status=Event.Status.PUBLISHED,
            starts_at=now + timedelta(days=1),
            ends_at=now + timedelta(days=1, hours=2),
        )

        ticket_type = TicketType.objects.create(
            event=event,
            name="General Admission",
            price_cents=2500,
            total_quantity=100,
            held_quantity=1,
        )

        reservation = Reservation.objects.create(
            customer=customer,
            ticket_type=ticket_type,
            quantity=1,
            status=Reservation.Status.ACTIVE,
            expires_at=now + timedelta(minutes=10),
        )

        with self.assertRaises(ValidationError):
            cancel_reservation(
                reservation=reservation,
                customer=organizer,
            )

    def test_cancelled_reservation_cannot_be_cancelled_again(self):
        organizer = User.objects.create_user(
            username="alreadycancelledorganizer",
            role=User.Role.ORGANIZER,
        )

        customer = User.objects.create_user(
            username="alreadycancelledcustomer",
            role=User.Role.CUSTOMER,
        )

        now = timezone.now()

        event = Event.objects.create(
            organizer=organizer,
            title="Already Cancelled Test",
            status=Event.Status.PUBLISHED,
            starts_at=now + timedelta(days=1),
            ends_at=now + timedelta(days=1, hours=2),
        )

        ticket_type = TicketType.objects.create(
            event=event,
            name="General Admission",
            price_cents=2500,
            total_quantity=100,
        )

        reservation = Reservation.objects.create(
            customer=customer,
            ticket_type=ticket_type,
            quantity=1,
            status=Reservation.Status.CANCELLED,
            expires_at=now + timedelta(minutes=10),
        )

        with self.assertRaises(ValidationError):
            cancel_reservation(
                reservation=reservation,
                customer=customer,
            )

    def test_active_reservation_can_be_cancelled_and_releases_inventory(self):
        organizer = User.objects.create_user(
            username="successfulcancelorganizer",
            role=User.Role.ORGANIZER,
        )

        customer = User.objects.create_user(
            username="successfulcancelcustomer",
            role=User.Role.CUSTOMER,
        )

        now = timezone.now()

        event = Event.objects.create(
            organizer=organizer,
            title="Successful Cancellation Test",
            status=Event.Status.PUBLISHED,
            starts_at=now + timedelta(days=1),
            ends_at=now + timedelta(days=1, hours=2),
        )

        ticket_type = TicketType.objects.create(
            event=event,
            name="General Admission",
            price_cents=2500,
            total_quantity=100,
            held_quantity=2,
        )

        reservation = Reservation.objects.create(
            customer=customer,
            ticket_type=ticket_type,
            quantity=2,
            status=Reservation.Status.ACTIVE,
            expires_at=now + timedelta(minutes=10),
        )

        cancelled_reservation = cancel_reservation(
            reservation=reservation,
            customer=customer,
        )

        ticket_type.refresh_from_db()

        self.assertEqual(
            cancelled_reservation.status,
            Reservation.Status.CANCELLED,
        )

        self.assertEqual(ticket_type.held_quantity, 0)
        self.assertTrue(
            AuditLog.objects.filter(
                actor=customer,
                action="reservation.cancelled",
                target_type="reservations.Reservation",
                target_id=str(cancelled_reservation.id),
                metadata__quantity=2,
            ).exists()
        )

    def test_expired_reservation_cannot_be_cancelled(self):
        organizer = User.objects.create_user(
            username="expiredcancelorganizer",
            role=User.Role.ORGANIZER,
        )

        customer = User.objects.create_user(
            username="expiredcancelcustomer",
            role=User.Role.CUSTOMER,
        )

        now = timezone.now()

        event = Event.objects.create(
            organizer=organizer,
            title="Expired Cancellation Test",
            status=Event.Status.PUBLISHED,
            starts_at=now + timedelta(days=1),
            ends_at=now + timedelta(days=1, hours=2),
        )

        ticket_type = TicketType.objects.create(
            event=event,
            name="General Admission",
            price_cents=2500,
            total_quantity=100,
            held_quantity=2,
        )

        reservation = Reservation.objects.create(
            customer=customer,
            ticket_type=ticket_type,
            quantity=2,
            status=Reservation.Status.ACTIVE,
            expires_at=now - timedelta(minutes=1),
        )

        with self.assertRaises(ValidationError):
            cancel_reservation(
                reservation=reservation,
                customer=customer,
            )

        reservation.refresh_from_db()
        ticket_type.refresh_from_db()

        self.assertEqual(
            reservation.status,
            Reservation.Status.EXPIRED,
        )

        self.assertEqual(ticket_type.held_quantity, 0)
class ReservationExpirationServiceTests(TestCase):
    @override_settings(
        EMAIL_BACKEND="django.core.mail.backends.locmem.EmailBackend",
    )
    def test_expire_reservations_for_ticket_type(self):
        organizer = User.objects.create_user(
            username="expirationserviceorganizer",
            role=User.Role.ORGANIZER,
        )

        customer = User.objects.create_user(
            username="expirationservicecustomer",
            email="expirationservicecustomer@example.com",
            role=User.Role.CUSTOMER,
        )

        now = timezone.now()

        event = Event.objects.create(
            organizer=organizer,
            title="Expiration Service Test",
            status=Event.Status.PUBLISHED,
            starts_at=now + timedelta(days=1),
            ends_at=now + timedelta(days=1, hours=2),
        )

        ticket_type = TicketType.objects.create(
            event=event,
            name="General Admission",
            price_cents=2500,
            total_quantity=100,
            held_quantity=5,
        )

        expired_reservation = Reservation.objects.create(
            customer=customer,
            ticket_type=ticket_type,
            quantity=2,
            status=Reservation.Status.ACTIVE,
            expires_at=now - timedelta(minutes=1),
        )

        active_reservation = Reservation.objects.create(
            customer=customer,
            ticket_type=ticket_type,
            quantity=3,
            status=Reservation.Status.ACTIVE,
            expires_at=now + timedelta(minutes=10),
        )

        expired_count = expire_reservations_for_ticket_type(
            ticket_type_id=ticket_type.id,
        )

        expired_reservation.refresh_from_db()
        active_reservation.refresh_from_db()
        ticket_type.refresh_from_db()

        self.assertEqual(expired_count, 1)

        self.assertEqual(
            expired_reservation.status,
            Reservation.Status.EXPIRED,
        )

        self.assertEqual(
            active_reservation.status,
            Reservation.Status.ACTIVE,
        )

        self.assertEqual(ticket_type.held_quantity, 3)
        self.assertTrue(
            AuditLog.objects.filter(
                actor=customer,
                action="reservation.expired",
                target_type="reservations.Reservation",
                target_id=str(expired_reservation.id),
                metadata__quantity=2,
            ).exists()
        )
        self.assertEqual(len(mail.outbox), 1)
        self.assertEqual(
            mail.outbox[0].to,
            ["expirationservicecustomer@example.com"],
        )
class ReservationExpirationTaskTests(TestCase):
    def test_expire_due_reservations(self):
        organizer = User.objects.create_user(
            username="expirationtaskorganizer",
            role=User.Role.ORGANIZER,
        )

        customer = User.objects.create_user(
            username="expirationtaskcustomer",
            role=User.Role.CUSTOMER,
        )

        now = timezone.now()

        event = Event.objects.create(
            organizer=organizer,
            title="Expiration Task Test",
            status=Event.Status.PUBLISHED,
            starts_at=now + timedelta(days=1),
            ends_at=now + timedelta(days=1, hours=2),
        )

        ticket_type = TicketType.objects.create(
            event=event,
            name="General Admission",
            price_cents=2500,
            total_quantity=100,
            held_quantity=2,
        )

        reservation = Reservation.objects.create(
            customer=customer,
            ticket_type=ticket_type,
            quantity=2,
            status=Reservation.Status.ACTIVE,
            expires_at=now - timedelta(minutes=1),
        )

        expired_count = expire_due_reservations.run()

        reservation.refresh_from_db()
        ticket_type.refresh_from_db()

        self.assertEqual(expired_count, 1)

        self.assertEqual(
            reservation.status,
            Reservation.Status.EXPIRED,
        )

        self.assertEqual(ticket_type.held_quantity, 0)
