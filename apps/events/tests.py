from django.contrib.auth import get_user_model
from django.db import IntegrityError, transaction
from django.test import TestCase
from django.utils import timezone

from .models import Event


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