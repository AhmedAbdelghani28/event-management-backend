from django.core.exceptions import ValidationError

from .models import Event


def create_event(
    *,
    organizer,
    title,
    starts_at,
    ends_at,
    description="",
):
    if organizer.role != organizer.Role.ORGANIZER:
        raise ValidationError(
            {"organizer": "Only organizers can create events."}
        )

    return Event.objects.create(
        organizer=organizer,
        title=title,
        description=description,
        starts_at=starts_at,
        ends_at=ends_at,
    )