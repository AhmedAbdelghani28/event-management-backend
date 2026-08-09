from django.core.exceptions import ValidationError
from django.utils import timezone

from .models import Event, TicketType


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

    if starts_at >= ends_at:
        raise ValidationError(
            {"ends_at": "Event end time must be after start time."}
        )

    return Event.objects.create(
        organizer=organizer,
        title=title,
        description=description,
        starts_at=starts_at,
        ends_at=ends_at,
    )


def publish_event(*, event, organizer):
    if organizer.role != organizer.Role.ORGANIZER:
        raise ValidationError(
            {"organizer": "Only organizers can publish events."}
        )

    if event.organizer_id != organizer.id:
        raise ValidationError(
            {"organizer": "You can only publish your own events."}
        )

    if event.status != Event.Status.DRAFT:
        raise ValidationError(
            {"status": "Only draft events can be published."}
        )

    if event.starts_at <= timezone.now():
        raise ValidationError(
            {"starts_at": "Event start time must be in the future."}
        )

    event.status = Event.Status.PUBLISHED
    event.save(update_fields=["status", "updated_at"])

    return event


def update_event_details(
        *,
        event,
        organizer,
        title,
        description,
):
    if organizer.role != organizer.Role.ORGANIZER:
        raise ValidationError(
            {"organizer": "Only organizers can update events."}
        )

    if event.organizer_id != organizer.id:
        raise ValidationError(
            {"organizer": "You can only update your own events."}
        )

    event.title = title
    event.description = description

    event.save(
        update_fields=[
            "title",
            "description",
            "updated_at",
        ]
    )

    return event
def update_event_schedule(
    *,
    event,
    organizer,
    starts_at,
    ends_at,
):
    if organizer.role != organizer.Role.ORGANIZER:
        raise ValidationError(
            {"organizer": "Only organizers can update event schedules."}
        )

    if event.organizer_id != organizer.id:
        raise ValidationError(
            {"organizer": "You can only update your own events."}
        )

    if event.status != Event.Status.DRAFT:
        raise ValidationError(
            {"status": "Published event schedules cannot be changed."}
        )

    if starts_at >= ends_at:
        raise ValidationError(
            {"ends_at": "Event end time must be after start time."}
        )

    event.starts_at = starts_at
    event.ends_at = ends_at

    event.save(
        update_fields=[
            "starts_at",
            "ends_at",
            "updated_at",
        ]
    )

    return event
def create_ticket_type(
    *,
    event,
    organizer,
    name,
    price_cents,
    total_quantity,
    hold_duration_minutes=10,
):
    if organizer.role != organizer.Role.ORGANIZER:
        raise ValidationError(
            {"organizer": "Only organizers can create ticket types."}
        )

    if event.organizer_id != organizer.id:
        raise ValidationError(
            {"organizer": "You can only add ticket types to your own events."}
        )

    if event.status != Event.Status.DRAFT:
        raise ValidationError(
            {"status": "Ticket types can only be added to draft events."}
        )
    if price_cents < 0:
        raise ValidationError(
            {"price_cents": "Ticket price cannot be negative."}
        )
    if total_quantity <= 0:
        raise ValidationError(
            {"total_quantity": "Total ticket quantity must be greater than zero."}
        )
    if hold_duration_minutes <= 0:
        raise ValidationError(
            {
                "hold_duration_minutes":
                    "Hold duration must be greater than zero."
            }
        )

    return TicketType.objects.create(
        event=event,
        name=name,
        price_cents=price_cents,
        total_quantity=total_quantity,
        hold_duration_minutes=hold_duration_minutes,
    )
def update_ticket_type_name(
    *,
    ticket_type,
    organizer,
    name,
):
    if organizer.role != organizer.Role.ORGANIZER:
        raise ValidationError(
            {"organizer": "Only organizers can update ticket types."}
        )

    if ticket_type.event.organizer_id != organizer.id:
        raise ValidationError(
            {"organizer": "You can only update ticket types for your own events."}
        )

    ticket_type.name = name
    ticket_type.save(
        update_fields=[
            "name",
            "updated_at",
        ]
    )

    return ticket_type
def update_ticket_type_configuration(
    *,
    ticket_type,
    organizer,
    price_cents,
    total_quantity,
    hold_duration_minutes,
):
    if organizer.role != organizer.Role.ORGANIZER:
        raise ValidationError(
            {"organizer": "Only organizers can update ticket types."}
        )

    if ticket_type.event.organizer_id != organizer.id:
        raise ValidationError(
            {"organizer": "You can only update ticket types for your own events."}
        )

    if ticket_type.event.status != Event.Status.DRAFT:
        raise ValidationError(
            {"status": "Published ticket type configuration cannot be changed."}
        )

    if price_cents < 0:
        raise ValidationError(
            {"price_cents": "Ticket price cannot be negative."}
        )

    if total_quantity <= 0:
        raise ValidationError(
            {"total_quantity": "Total ticket quantity must be greater than zero."}
        )

    if hold_duration_minutes <= 0:
        raise ValidationError(
            {
                "hold_duration_minutes":
                    "Hold duration must be greater than zero."
            }
        )

    if ticket_type.held_quantity + ticket_type.sold_quantity > total_quantity:
        raise ValidationError(
            {
                "total_quantity":
                    "Total quantity cannot be less than held and sold tickets."
            }
        )

    ticket_type.price_cents = price_cents
    ticket_type.total_quantity = total_quantity
    ticket_type.hold_duration_minutes = hold_duration_minutes

    ticket_type.save(
        update_fields=[
            "price_cents",
            "total_quantity",
            "hold_duration_minutes",
            "updated_at",
        ]
    )

    return ticket_type
def delete_ticket_type(
    *,
    ticket_type,
    organizer,
):
    if organizer.role != organizer.Role.ORGANIZER:
        raise ValidationError(
            {"organizer": "Only organizers can delete ticket types."}
        )

    if ticket_type.event.organizer_id != organizer.id:
        raise ValidationError(
            {"organizer": "You can only delete ticket types for your own events."}
        )

    if ticket_type.event.status != Event.Status.DRAFT:
        raise ValidationError(
            {"status": "Ticket types cannot be deleted after the event is published."}
        )

    ticket_type.delete()
def delete_event(
    *,
    event,
    organizer,
):
    if organizer.role != organizer.Role.ORGANIZER:
        raise ValidationError(
            {"organizer": "Only organizers can delete events."}
        )

    if event.organizer_id != organizer.id:
        raise ValidationError(
            {"organizer": "You can only delete your own events."}
        )

    if event.status != Event.Status.DRAFT:
        raise ValidationError(
            {"status": "Published events cannot be deleted."}
        )

    event.delete()