from datetime import timedelta

from django.contrib.auth import get_user_model
from django.core.exceptions import ValidationError
from django.db import IntegrityError, transaction
from django.test import TestCase
from django.utils import timezone

from .models import Event
from .services import create_event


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