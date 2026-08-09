from datetime import timedelta
from .services import create_event, publish_event, update_event_details
from django.contrib.auth import get_user_model
from django.core.exceptions import ValidationError
from django.db import IntegrityError, transaction
from django.test import TestCase
from django.utils import timezone
from .services import create_event, publish_event
from .models import Event
from .models import Event, TicketType
from .services import create_event
from .services import (
    create_event,
    publish_event,
    update_event_details,
    update_event_schedule,
    create_ticket_type,
    update_ticket_type_name,
    update_ticket_type_configuration,
    delete_ticket_type,
    delete_event
)

User = get_user_model()


class EventModelTests(TestCase):
    def test_event_end_must_be_after_start(self):
        organizer = User.objects.create_user(
            username="eventtest",
            role=User.Role.ORGANIZER,
        )

        now = timezone.now()

        with self.assertRaises(IntegrityError):
            with transaction.atomic():
                Event.objects.create(
                    organizer=organizer,
                    title="Invalid Event",
                    starts_at=now,
                    ends_at=now,
                )


class EventServiceTests(TestCase):
    def test_customer_cannot_create_event(self):
        customer = User.objects.create_user(
            username="customer",
            role=User.Role.CUSTOMER,
        )

        now = timezone.now()

        with self.assertRaises(ValidationError):
            create_event(
                organizer=customer,
                title="Invalid Event",
                starts_at=now,
                ends_at=now + timedelta(hours=2),
            )

    def test_organizer_can_create_event(self):
        organizer = User.objects.create_user(
            username="organizer",
            role=User.Role.ORGANIZER,
        )

        now = timezone.now()

        event = create_event(
            organizer=organizer,
            title="Tech Conference",
            starts_at=now + timedelta(days=1),
            ends_at=now + timedelta(days=1, hours=2),
        )

        self.assertEqual(event.organizer, organizer)
        self.assertEqual(event.title, "Tech Conference")
        self.assertEqual(event.status, Event.Status.DRAFT)

    def test_owner_can_publish_future_draft_event(self):
        organizer = User.objects.create_user(
            username="publisher",
            role=User.Role.ORGANIZER,
        )

        now = timezone.now()

        event = create_event(
            organizer=organizer,
            title="Future Event",
            starts_at=now + timedelta(days=1),
            ends_at=now + timedelta(days=1, hours=2),
        )

        published_event = publish_event(
            event=event,
            organizer=organizer,
        )

        self.assertEqual(
            published_event.status,
            Event.Status.PUBLISHED,
        )

    def test_organizer_cannot_publish_another_organizers_event(self):
        owner = User.objects.create_user(
            username="owner",
            role=User.Role.ORGANIZER,
        )

        other_organizer = User.objects.create_user(
            username="otherorganizer",
            role=User.Role.ORGANIZER,
        )

        now = timezone.now()

        event = create_event(
            organizer=owner,
            title="Owner Event",
            starts_at=now + timedelta(days=1),
            ends_at=now + timedelta(days=1, hours=2),
        )

        with self.assertRaises(ValidationError):
            publish_event(
                event=event,
                organizer=other_organizer,
            )

    def test_create_event_rejects_invalid_time_range(self):
        organizer = User.objects.create_user(
            username="organizer2",
            role=User.Role.ORGANIZER,
        )

        now = timezone.now()

        with self.assertRaises(ValidationError):
            create_event(
                organizer=organizer,
                title="Invalid Time Event",
                starts_at=now,
                ends_at=now,
            )

    def test_published_event_cannot_be_published_again(self):
        organizer = User.objects.create_user(
            username="repeatpublisher",
            role=User.Role.ORGANIZER,
        )

        now = timezone.now()

        event = create_event(
            organizer=organizer,
            title="One Time Publish",
            starts_at=now + timedelta(days=1),
            ends_at=now + timedelta(days=1, hours=2),
        )

        publish_event(
            event=event,
            organizer=organizer,
        )

        with self.assertRaises(ValidationError):
            publish_event(
                event=event,
                organizer=organizer,
            )

    def test_event_that_has_started_cannot_be_published(self):
        organizer = User.objects.create_user(
            username="latepublisher",
            role=User.Role.ORGANIZER,
        )

        now = timezone.now()

        event = Event.objects.create(
            organizer=organizer,
            title="Already Started Event",
            starts_at=now - timedelta(hours=2),
            ends_at=now + timedelta(hours=2),
        )

        with self.assertRaises(ValidationError):
            publish_event(
                event=event,
                organizer=organizer,
            )

    def test_customer_cannot_publish_event(self):
        owner = User.objects.create_user(
            username="eventowner",
            role=User.Role.ORGANIZER,
        )

        customer = User.objects.create_user(
            username="publishcustomer",
            role=User.Role.CUSTOMER,
        )

        now = timezone.now()

        event = create_event(
            organizer=owner,
            title="Future Event",
            starts_at=now + timedelta(days=1),
            ends_at=now + timedelta(days=1, hours=2),
        )

        with self.assertRaises(ValidationError):
            publish_event(
                event=event,
                organizer=customer,
            )

    def test_owner_can_update_event_details(self):
        organizer = User.objects.create_user(
            username="eventeditor",
            role=User.Role.ORGANIZER,
        )

        now = timezone.now()

        event = create_event(
            organizer=organizer,
            title="Old Title",
            description="Old Description",
            starts_at=now + timedelta(days=1),
            ends_at=now + timedelta(days=1, hours=2),
        )

        updated_event = update_event_details(
            event=event,
            organizer=organizer,
            title="New Title",
            description="New Description",
        )

        self.assertEqual(updated_event.title, "New Title")
        self.assertEqual(updated_event.description, "New Description")

    def test_organizer_cannot_update_another_organizers_event(self):
        owner = User.objects.create_user(
            username="updateowner",
            role=User.Role.ORGANIZER,
        )

        other_organizer = User.objects.create_user(
            username="othereditor",
            role=User.Role.ORGANIZER,
        )

        now = timezone.now()

        event = create_event(
            organizer=owner,
            title="Owner Event",
            description="Original",
            starts_at=now + timedelta(days=1),
            ends_at=now + timedelta(days=1, hours=2),
        )

        with self.assertRaises(ValidationError):
            update_event_details(
                event=event,
                organizer=other_organizer,
                title="Changed",
                description="Changed",
            )

    def test_customer_cannot_update_event(self):
        owner = User.objects.create_user(
            username="detailowner",
            role=User.Role.ORGANIZER,
        )

        customer = User.objects.create_user(
            username="detailcustomer",
            role=User.Role.CUSTOMER,
        )

        now = timezone.now()

        event = create_event(
            organizer=owner,
            title="Original Title",
            description="Original Description",
            starts_at=now + timedelta(days=1),
            ends_at=now + timedelta(days=1, hours=2),
        )

        with self.assertRaises(ValidationError):
            update_event_details(
                event=event,
                organizer=customer,
                title="Changed",
                description="Changed",
            )

    def test_owner_can_update_published_event_details(self):
        organizer = User.objects.create_user(
            username="publishededitor",
            role=User.Role.ORGANIZER,
        )

        now = timezone.now()

        event = create_event(
            organizer=organizer,
            title="Old Published Title",
            description="Old Description",
            starts_at=now + timedelta(days=1),
            ends_at=now + timedelta(days=1, hours=2),
        )

        publish_event(
            event=event,
            organizer=organizer,
        )

        updated_event = update_event_details(
            event=event,
            organizer=organizer,
            title="New Published Title",
            description="New Published Description",
        )

        self.assertEqual(updated_event.title, "New Published Title")
        self.assertEqual(
            updated_event.description,
            "New Published Description",
        )

    def test_owner_can_update_draft_event_schedule(self):
        organizer = User.objects.create_user(
            username="scheduleeditor",
            role=User.Role.ORGANIZER,
        )

        now = timezone.now()

        event = create_event(
            organizer=organizer,
            title="Draft Event",
            starts_at=now + timedelta(days=1),
            ends_at=now + timedelta(days=1, hours=2),
        )

        new_starts_at = now + timedelta(days=2)
        new_ends_at = now + timedelta(days=2, hours=3)

        updated_event = update_event_schedule(
            event=event,
            organizer=organizer,
            starts_at=new_starts_at,
            ends_at=new_ends_at,
        )

        self.assertEqual(updated_event.starts_at, new_starts_at)
        self.assertEqual(updated_event.ends_at, new_ends_at)

    def test_published_event_schedule_cannot_be_changed(self):
        organizer = User.objects.create_user(
            username="publishedscheduleowner",
            role=User.Role.ORGANIZER,
        )

        now = timezone.now()

        event = create_event(
            organizer=organizer,
            title="Published Event",
            starts_at=now + timedelta(days=1),
            ends_at=now + timedelta(days=1, hours=2),
        )

        publish_event(
            event=event,
            organizer=organizer,
        )

        with self.assertRaises(ValidationError):
            update_event_schedule(
                event=event,
                organizer=organizer,
                starts_at=now + timedelta(days=2),
                ends_at=now + timedelta(days=2, hours=3),
            )

    def test_organizer_cannot_update_another_organizers_event_schedule(self):
        owner = User.objects.create_user(
            username="scheduleowner",
            role=User.Role.ORGANIZER,
        )

        other_organizer = User.objects.create_user(
            username="otherscheduleeditor",
            role=User.Role.ORGANIZER,
        )

        now = timezone.now()

        event = create_event(
            organizer=owner,
            title="Owner Draft Event",
            starts_at=now + timedelta(days=1),
            ends_at=now + timedelta(days=1, hours=2),
        )

        with self.assertRaises(ValidationError):
            update_event_schedule(
                event=event,
                organizer=other_organizer,
                starts_at=now + timedelta(days=2),
                ends_at=now + timedelta(days=2, hours=3),
            )

    def test_customer_cannot_update_event_schedule(self):
        owner = User.objects.create_user(
            username="scheduleowner2",
            role=User.Role.ORGANIZER,
        )

        customer = User.objects.create_user(
            username="schedulecustomer",
            role=User.Role.CUSTOMER,
        )

        now = timezone.now()

        event = create_event(
            organizer=owner,
            title="Draft Event",
            starts_at=now + timedelta(days=1),
            ends_at=now + timedelta(days=1, hours=2),
        )

        with self.assertRaises(ValidationError):
            update_event_schedule(
                event=event,
                organizer=customer,
                starts_at=now + timedelta(days=2),
                ends_at=now + timedelta(days=2, hours=3),
            )

    def test_update_event_schedule_rejects_invalid_time_range(self):
        organizer = User.objects.create_user(
            username="invalidscheduleowner",
            role=User.Role.ORGANIZER,
        )

        now = timezone.now()

        event = create_event(
            organizer=organizer,
            title="Draft Event",
            starts_at=now + timedelta(days=1),
            ends_at=now + timedelta(days=1, hours=2),
        )

        new_starts_at = now + timedelta(days=3)

        with self.assertRaises(ValidationError):
            update_event_schedule(
                event=event,
                organizer=organizer,
                starts_at=new_starts_at,
                ends_at=new_starts_at,
            )

    def test_owner_can_delete_draft_event(self):
        organizer = User.objects.create_user(
            username="eventdeleteowner",
            role=User.Role.ORGANIZER,
        )

        now = timezone.now()

        event = create_event(
            organizer=organizer,
            title="Draft Event",
            starts_at=now + timedelta(days=1),
            ends_at=now + timedelta(days=1, hours=2),
        )

        event_id = event.id

        delete_event(
            event=event,
            organizer=organizer,
        )

        self.assertFalse(
            Event.objects.filter(id=event_id).exists()
        )

    def test_published_event_cannot_be_deleted(self):
        organizer = User.objects.create_user(
            username="publishedeventdeleteowner",
            role=User.Role.ORGANIZER,
        )

        now = timezone.now()

        event = create_event(
            organizer=organizer,
            title="Published Event",
            starts_at=now + timedelta(days=1),
            ends_at=now + timedelta(days=1, hours=2),
        )

        publish_event(
            event=event,
            organizer=organizer,
        )

        with self.assertRaises(ValidationError):
            delete_event(
                event=event,
                organizer=organizer,
            )

    def test_organizer_cannot_delete_another_organizers_event(self):
        owner = User.objects.create_user(
            username="eventdeleteowner2",
            role=User.Role.ORGANIZER,
        )

        other_organizer = User.objects.create_user(
            username="othereventdeleter",
            role=User.Role.ORGANIZER,
        )

        now = timezone.now()

        event = create_event(
            organizer=owner,
            title="Draft Event",
            starts_at=now + timedelta(days=1),
            ends_at=now + timedelta(days=1, hours=2),
        )

        with self.assertRaises(ValidationError):
            delete_event(
                event=event,
                organizer=other_organizer,
            )

    def test_customer_cannot_delete_event(self):
        owner = User.objects.create_user(
            username="eventdeleteowner3",
            role=User.Role.ORGANIZER,
        )

        customer = User.objects.create_user(
            username="eventdeletecustomer",
            role=User.Role.CUSTOMER,
        )

        now = timezone.now()

        event = create_event(
            organizer=owner,
            title="Draft Event",
            starts_at=now + timedelta(days=1),
            ends_at=now + timedelta(days=1, hours=2),
        )

        with self.assertRaises(ValidationError):
            delete_event(
                event=event,
                organizer=customer,
            )


class TicketTypeModelTests(TestCase):
    def test_ticket_type_price_cannot_be_negative(self):
        organizer = User.objects.create_user(
            username="ticketpriceowner",
            role=User.Role.ORGANIZER,
        )

        now = timezone.now()

        event = Event.objects.create(
            organizer=organizer,
            title="Ticket Price Test",
            starts_at=now + timedelta(days=1),
            ends_at=now + timedelta(days=1, hours=2),
        )

        with self.assertRaises(IntegrityError):
            with transaction.atomic():
                TicketType.objects.create(
                    event=event,
                    name="Invalid Ticket",
                    price_cents=-100,
                    total_quantity=10,
                )

    def test_ticket_type_total_quantity_must_be_positive(self):
        organizer = User.objects.create_user(
            username="ticketquantityowner",
            role=User.Role.ORGANIZER,
        )

        now = timezone.now()

        event = Event.objects.create(
            organizer=organizer,
            title="Ticket Quantity Test",
            starts_at=now + timedelta(days=1),
            ends_at=now + timedelta(days=1, hours=2),
        )

        with self.assertRaises(IntegrityError):
            with transaction.atomic():
                TicketType.objects.create(
                    event=event,
                    name="Invalid Ticket",
                    price_cents=1000,
                    total_quantity=0,
                )

    def test_ticket_type_held_quantity_cannot_be_negative(self):
        organizer = User.objects.create_user(
            username="heldquantityowner",
            role=User.Role.ORGANIZER,
        )

        now = timezone.now()

        event = Event.objects.create(
            organizer=organizer,
            title="Held Quantity Test",
            starts_at=now + timedelta(days=1),
            ends_at=now + timedelta(days=1, hours=2),
        )

        with self.assertRaises(IntegrityError):
            with transaction.atomic():
                TicketType.objects.create(
                    event=event,
                    name="Invalid Ticket",
                    price_cents=1000,
                    total_quantity=10,
                    held_quantity=-1,
                )

    def test_ticket_type_sold_quantity_cannot_be_negative(self):
        organizer = User.objects.create_user(
            username="soldquantityowner",
            role=User.Role.ORGANIZER,
        )

        now = timezone.now()

        event = Event.objects.create(
            organizer=organizer,
            title="Sold Quantity Test",
            starts_at=now + timedelta(days=1),
            ends_at=now + timedelta(days=1, hours=2),
        )

        with self.assertRaises(IntegrityError):
            with transaction.atomic():
                TicketType.objects.create(
                    event=event,
                    name="Invalid Ticket",
                    price_cents=1000,
                    total_quantity=10,
                    sold_quantity=-1,
                )

    def test_ticket_type_inventory_cannot_exceed_total_quantity(self):
        organizer = User.objects.create_user(
            username="inventoryconstraintowner",
            role=User.Role.ORGANIZER,
        )

        now = timezone.now()

        event = Event.objects.create(
            organizer=organizer,
            title="Inventory Constraint Test",
            starts_at=now + timedelta(days=1),
            ends_at=now + timedelta(days=1, hours=2),
        )

        with self.assertRaises(IntegrityError):
            with transaction.atomic():
                TicketType.objects.create(
                    event=event,
                    name="Invalid Inventory Ticket",
                    price_cents=1000,
                    total_quantity=10,
                    held_quantity=6,
                    sold_quantity=5,
                )

    def test_ticket_type_hold_duration_must_be_positive(self):
        organizer = User.objects.create_user(
            username="holddurationowner",
            role=User.Role.ORGANIZER,
        )

        now = timezone.now()

        event = Event.objects.create(
            organizer=organizer,
            title="Hold Duration Test",
            starts_at=now + timedelta(days=1),
            ends_at=now + timedelta(days=1, hours=2),
        )

        with self.assertRaises(IntegrityError):
            with transaction.atomic():
                TicketType.objects.create(
                    event=event,
                    name="Invalid Hold Ticket",
                    price_cents=1000,
                    total_quantity=10,
                    hold_duration_minutes=0,
                )

    def test_available_quantity(self):
        organizer = User.objects.create_user(
            username="availablequantityowner",
            role=User.Role.ORGANIZER,
        )

        now = timezone.now()

        event = Event.objects.create(
            organizer=organizer,
            title="Available Quantity Test",
            starts_at=now + timedelta(days=1),
            ends_at=now + timedelta(days=1, hours=2),
        )

        ticket_type = TicketType.objects.create(
            event=event,
            name="General Admission",
            price_cents=2500,
            total_quantity=100,
            held_quantity=20,
            sold_quantity=30,
        )

        self.assertEqual(ticket_type.available_quantity, 50)


class TicketTypeServiceTests(TestCase):
    def test_owner_can_create_ticket_type_for_draft_event(self):
        organizer = User.objects.create_user(
            username="tickettypeowner",
            role=User.Role.ORGANIZER,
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

        self.assertEqual(ticket_type.event, event)
        self.assertEqual(ticket_type.name, "General Admission")
        self.assertEqual(ticket_type.price_cents, 2500)
        self.assertEqual(ticket_type.total_quantity, 100)
        self.assertEqual(ticket_type.held_quantity, 0)
        self.assertEqual(ticket_type.sold_quantity, 0)
        self.assertEqual(ticket_type.hold_duration_minutes, 10)

    def test_organizer_cannot_create_ticket_type_for_another_organizers_event(self):
        owner = User.objects.create_user(
            username="ticketowner",
            role=User.Role.ORGANIZER,
        )

        other_organizer = User.objects.create_user(
            username="otherticketorganizer",
            role=User.Role.ORGANIZER,
        )

        now = timezone.now()

        event = create_event(
            organizer=owner,
            title="Owner Draft Event",
            starts_at=now + timedelta(days=1),
            ends_at=now + timedelta(days=1, hours=2),
        )

        with self.assertRaises(ValidationError):
            create_ticket_type(
                event=event,
                organizer=other_organizer,
                name="General Admission",
                price_cents=2500,
                total_quantity=100,
            )

    def test_customer_cannot_create_ticket_type(self):
        owner = User.objects.create_user(
            username="ticketroleowner",
            role=User.Role.ORGANIZER,
        )

        customer = User.objects.create_user(
            username="ticketcustomer",
            role=User.Role.CUSTOMER,
        )

        now = timezone.now()

        event = create_event(
            organizer=owner,
            title="Draft Event",
            starts_at=now + timedelta(days=1),
            ends_at=now + timedelta(days=1, hours=2),
        )

        with self.assertRaises(ValidationError):
            create_ticket_type(
                event=event,
                organizer=customer,
                name="General Admission",
                price_cents=2500,
                total_quantity=100,
            )

    def test_ticket_type_cannot_be_added_to_published_event(self):
        organizer = User.objects.create_user(
            username="publishedticketowner",
            role=User.Role.ORGANIZER,
        )

        now = timezone.now()

        event = create_event(
            organizer=organizer,
            title="Published Event",
            starts_at=now + timedelta(days=1),
            ends_at=now + timedelta(days=1, hours=2),
        )

        publish_event(
            event=event,
            organizer=organizer,
        )

        with self.assertRaises(ValidationError):
            create_ticket_type(
                event=event,
                organizer=organizer,
                name="General Admission",
                price_cents=2500,
                total_quantity=100,
            )

    def test_create_ticket_type_rejects_negative_price(self):
        organizer = User.objects.create_user(
            username="negativepriceowner",
            role=User.Role.ORGANIZER,
        )

        now = timezone.now()

        event = create_event(
            organizer=organizer,
            title="Draft Event",
            starts_at=now + timedelta(days=1),
            ends_at=now + timedelta(days=1, hours=2),
        )

        with self.assertRaises(ValidationError):
            create_ticket_type(
                event=event,
                organizer=organizer,
                name="Invalid Ticket",
                price_cents=-100,
                total_quantity=10,
            )

    def test_create_ticket_type_rejects_non_positive_total_quantity(self):
        organizer = User.objects.create_user(
            username="invalidquantityowner",
            role=User.Role.ORGANIZER,
        )

        now = timezone.now()

        event = create_event(
            organizer=organizer,
            title="Draft Event",
            starts_at=now + timedelta(days=1),
            ends_at=now + timedelta(days=1, hours=2),
        )

        with self.assertRaises(ValidationError):
            create_ticket_type(
                event=event,
                organizer=organizer,
                name="Invalid Ticket",
                price_cents=1000,
                total_quantity=0,
            )

    def test_create_ticket_type_rejects_non_positive_hold_duration(self):
        organizer = User.objects.create_user(
            username="invalidholdowner",
            role=User.Role.ORGANIZER,
        )

        now = timezone.now()

        event = create_event(
            organizer=organizer,
            title="Draft Event",
            starts_at=now + timedelta(days=1),
            ends_at=now + timedelta(days=1, hours=2),
        )

        with self.assertRaises(ValidationError):
            create_ticket_type(
                event=event,
                organizer=organizer,
                name="General Admission",
                price_cents=1000,
                total_quantity=10,
                hold_duration_minutes=0,
            )

    def test_owner_can_update_ticket_type_name(self):
        organizer = User.objects.create_user(
            username="ticketnameowner",
            role=User.Role.ORGANIZER,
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
            name="Old Name",
            price_cents=2500,
            total_quantity=100,
        )

        updated_ticket_type = update_ticket_type_name(
            ticket_type=ticket_type,
            organizer=organizer,
            name="VIP",
        )

        self.assertEqual(updated_ticket_type.name, "VIP")

    def test_organizer_cannot_update_another_organizers_ticket_type_name(self):
        owner = User.objects.create_user(
            username="ticketnameowner2",
            role=User.Role.ORGANIZER,
        )

        other_organizer = User.objects.create_user(
            username="otherticketnameeditor",
            role=User.Role.ORGANIZER,
        )

        now = timezone.now()

        event = create_event(
            organizer=owner,
            title="Draft Event",
            starts_at=now + timedelta(days=1),
            ends_at=now + timedelta(days=1, hours=2),
        )

        ticket_type = create_ticket_type(
            event=event,
            organizer=owner,
            name="General Admission",
            price_cents=2500,
            total_quantity=100,
        )

        with self.assertRaises(ValidationError):
            update_ticket_type_name(
                ticket_type=ticket_type,
                organizer=other_organizer,
                name="VIP",
            )

    def test_customer_cannot_update_ticket_type_name(self):
        owner = User.objects.create_user(
            username="ticketnameowner3",
            role=User.Role.ORGANIZER,
        )

        customer = User.objects.create_user(
            username="ticketnamecustomer",
            role=User.Role.CUSTOMER,
        )

        now = timezone.now()

        event = create_event(
            organizer=owner,
            title="Draft Event",
            starts_at=now + timedelta(days=1),
            ends_at=now + timedelta(days=1, hours=2),
        )

        ticket_type = create_ticket_type(
            event=event,
            organizer=owner,
            name="General Admission",
            price_cents=2500,
            total_quantity=100,
        )

        with self.assertRaises(ValidationError):
            update_ticket_type_name(
                ticket_type=ticket_type,
                organizer=customer,
                name="VIP",
            )

    def test_owner_can_update_published_ticket_type_name(self):
        organizer = User.objects.create_user(
            username="publishedticketnameowner",
            role=User.Role.ORGANIZER,
        )

        now = timezone.now()

        event = create_event(
            organizer=organizer,
            title="Published Event",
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

        publish_event(
            event=event,
            organizer=organizer,
        )

        updated_ticket_type = update_ticket_type_name(
            ticket_type=ticket_type,
            organizer=organizer,
            name="General Entry",
        )

        self.assertEqual(
            updated_ticket_type.name,
            "General Entry",
        )

    def test_owner_can_update_draft_ticket_type_configuration(self):
        organizer = User.objects.create_user(
            username="ticketconfigowner",
            role=User.Role.ORGANIZER,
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
            hold_duration_minutes=10,
        )

        updated_ticket_type = update_ticket_type_configuration(
            ticket_type=ticket_type,
            organizer=organizer,
            price_cents=3000,
            total_quantity=120,
            hold_duration_minutes=15,
        )

        self.assertEqual(updated_ticket_type.price_cents, 3000)
        self.assertEqual(updated_ticket_type.total_quantity, 120)
        self.assertEqual(updated_ticket_type.hold_duration_minutes, 15)

    def test_published_ticket_type_configuration_cannot_be_changed(self):
        organizer = User.objects.create_user(
            username="publishedconfigowner",
            role=User.Role.ORGANIZER,
        )

        now = timezone.now()

        event = create_event(
            organizer=organizer,
            title="Published Event",
            starts_at=now + timedelta(days=1),
            ends_at=now + timedelta(days=1, hours=2),
        )

        ticket_type = create_ticket_type(
            event=event,
            organizer=organizer,
            name="General Admission",
            price_cents=2500,
            total_quantity=100,
            hold_duration_minutes=10,
        )

        publish_event(
            event=event,
            organizer=organizer,
        )

        with self.assertRaises(ValidationError):
            update_ticket_type_configuration(
                ticket_type=ticket_type,
                organizer=organizer,
                price_cents=3000,
                total_quantity=120,
                hold_duration_minutes=15,
            )

    def test_organizer_cannot_update_another_organizers_ticket_type_configuration(self):
        owner = User.objects.create_user(
            username="ticketconfigowner2",
            role=User.Role.ORGANIZER,
        )

        other_organizer = User.objects.create_user(
            username="otherconfigeditor",
            role=User.Role.ORGANIZER,
        )

        now = timezone.now()

        event = create_event(
            organizer=owner,
            title="Draft Event",
            starts_at=now + timedelta(days=1),
            ends_at=now + timedelta(days=1, hours=2),
        )

        ticket_type = create_ticket_type(
            event=event,
            organizer=owner,
            name="General Admission",
            price_cents=2500,
            total_quantity=100,
            hold_duration_minutes=10,
        )

        with self.assertRaises(ValidationError):
            update_ticket_type_configuration(
                ticket_type=ticket_type,
                organizer=other_organizer,
                price_cents=3000,
                total_quantity=120,
                hold_duration_minutes=15,
            )

    def test_customer_cannot_update_ticket_type_configuration(self):
        owner = User.objects.create_user(
            username="ticketconfigowner3",
            role=User.Role.ORGANIZER,
        )

        customer = User.objects.create_user(
            username="ticketconfigcustomer",
            role=User.Role.CUSTOMER,
        )

        now = timezone.now()

        event = create_event(
            organizer=owner,
            title="Draft Event",
            starts_at=now + timedelta(days=1),
            ends_at=now + timedelta(days=1, hours=2),
        )

        ticket_type = create_ticket_type(
            event=event,
            organizer=owner,
            name="General Admission",
            price_cents=2500,
            total_quantity=100,
            hold_duration_minutes=10,
        )

        with self.assertRaises(ValidationError):
            update_ticket_type_configuration(
                ticket_type=ticket_type,
                organizer=customer,
                price_cents=3000,
                total_quantity=120,
                hold_duration_minutes=15,
            )

    def test_ticket_type_total_quantity_cannot_be_reduced_below_held_and_sold(self):
        organizer = User.objects.create_user(
            username="inventoryupdateowner",
            role=User.Role.ORGANIZER,
        )

        now = timezone.now()

        event = create_event(
            organizer=organizer,
            title="Draft Event",
            starts_at=now + timedelta(days=1),
            ends_at=now + timedelta(days=1, hours=2),
        )

        ticket_type = TicketType.objects.create(
            event=event,
            name="General Admission",
            price_cents=2500,
            total_quantity=10,
            held_quantity=3,
            sold_quantity=2,
            hold_duration_minutes=10,
        )

        with self.assertRaises(ValidationError):
            update_ticket_type_configuration(
                ticket_type=ticket_type,
                organizer=organizer,
                price_cents=2500,
                total_quantity=4,
                hold_duration_minutes=10,
            )

    def test_owner_can_delete_ticket_type_from_draft_event(self):
        organizer = User.objects.create_user(
            username="ticketdeleteowner",
            role=User.Role.ORGANIZER,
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

        ticket_type_id = ticket_type.id

        delete_ticket_type(
            ticket_type=ticket_type,
            organizer=organizer,
        )

        self.assertFalse(
            TicketType.objects.filter(id=ticket_type_id).exists()
        )

    def test_ticket_type_cannot_be_deleted_after_event_is_published(self):
        organizer = User.objects.create_user(
            username="publishedticketdeleteowner",
            role=User.Role.ORGANIZER,
        )

        now = timezone.now()

        event = create_event(
            organizer=organizer,
            title="Published Event",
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

        publish_event(
            event=event,
            organizer=organizer,
        )

        with self.assertRaises(ValidationError):
            delete_ticket_type(
                ticket_type=ticket_type,
                organizer=organizer,
            )

    def test_organizer_cannot_delete_another_organizers_ticket_type(self):
        owner = User.objects.create_user(
            username="ticketdeleteowner2",
            role=User.Role.ORGANIZER,
        )

        other_organizer = User.objects.create_user(
            username="otherticketdeleter",
            role=User.Role.ORGANIZER,
        )

        now = timezone.now()

        event = create_event(
            organizer=owner,
            title="Draft Event",
            starts_at=now + timedelta(days=1),
            ends_at=now + timedelta(days=1, hours=2),
        )

        ticket_type = create_ticket_type(
            event=event,
            organizer=owner,
            name="General Admission",
            price_cents=2500,
            total_quantity=100,
        )

        with self.assertRaises(ValidationError):
            delete_ticket_type(
                ticket_type=ticket_type,
                organizer=other_organizer,
            )

    def test_customer_cannot_delete_ticket_type(self):
        owner = User.objects.create_user(
            username="ticketdeleteowner3",
            role=User.Role.ORGANIZER,
        )

        customer = User.objects.create_user(
            username="ticketdeletecustomer",
            role=User.Role.CUSTOMER,
        )

        now = timezone.now()

        event = create_event(
            organizer=owner,
            title="Draft Event",
            starts_at=now + timedelta(days=1),
            ends_at=now + timedelta(days=1, hours=2),
        )

        ticket_type = create_ticket_type(
            event=event,
            organizer=owner,
            name="General Admission",
            price_cents=2500,
            total_quantity=100,
        )

        with self.assertRaises(ValidationError):
            delete_ticket_type(
                ticket_type=ticket_type,
                organizer=customer,
            )
