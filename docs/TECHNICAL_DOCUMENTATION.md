# Event Management Backend Technical Documentation

## Purpose

This document explains the internal design of the Event Management Backend project.

It is written for developers, reviewers, and technical evaluators who need to understand how the system is built, how the domain logic works, where each feature lives in the codebase, and how the major workflows connect together.

The README is the project entry point. This document is the deeper technical reference.

## System Overview

The project is a Django REST Framework backend for event ticketing and payment processing.

The system supports:

- user authentication with JWT;
- role-based access for customers, organizers, and support users;
- event and ticket type management logic;
- reservation holds with safe inventory accounting;
- payment attempt lifecycle management;
- Paymob payment-intention integration;
- Paymob webhook processing and HMAC verification;
- local Paymob simulation mode;
- order, ticket, and reconciliation creation;
- organizer sales reports;
- CSV and PDF exports;
- audit logging;
- email notifications;
- background reservation expiration with Celery.

## High-Level Architecture

The project uses a service-layer architecture.

HTTP views are kept thin. Business rules live in service modules. Database-sensitive workflows use transactions and row locking where needed.

```text
Client
  -> DRF View
    -> Service Layer
      -> Database Models
      -> External Provider Client
      -> Audit / Notification Side Effects
```

Important payment rule:

```text
Paymob HTTP requests must not happen while a database transaction is open.
```

This avoids holding database locks while waiting for an external network request.

## Application Map

```text
apps/accounts/
  Authentication model, roles, permissions, and current-user API.

apps/events/
  Event and ticket type models plus event lifecycle and inventory rules.

apps/reservations/
  Reservation model, hold/cancel/expire services, and Celery expiration task.

apps/payments/
  PaymentAttempt model, Paymob provider client, payment APIs, webhook logic,
  simulation mode, and payment finalization coordination.

apps/orders/
  Order and Ticket models, order creation service, organizer report services,
  CSV export, and PDF export.

apps/reconciliation/
  Reconciliation model for tracking order settlement state.

apps/audit/
  AuditLog model, audit recording service, middleware, and support audit API.

apps/notifications/
  Email notification services for payment and reservation events.
```

## Core Design Principles

### 1. Keep Business Logic Out Of Views

Views validate HTTP-level input and delegate real work to services.

This keeps the code easier to test and makes the domain logic reusable outside HTTP requests, such as from Celery tasks or shell scripts.

### 2. Use Transactions For Inventory And Payment State

Reservation and payment workflows modify inventory and status fields that must stay consistent.

The project uses `transaction.atomic()` and `select_for_update()` in the service layer to protect critical sections.

### 3. Make Payment Processing Idempotent

Payment systems retry callbacks. Users can also retry API requests.

The project protects against duplicates by using:

- idempotency keys;
- unique merchant references;
- unique Paymob transaction IDs;
- one pending payment attempt per reservation;
- idempotent successful callback handling.

### 4. Separate Provider Logic From Domain Logic

Paymob HTTP behavior lives in a provider/client module.

The payment service decides what the business workflow means. The Paymob client only knows how to speak to Paymob.

### 5. Record Important Operational Events

The audit system records both API write requests and important domain actions.

This helps support users understand what happened during reservations, payments, webhooks, order creation, and notifications.

## Documentation Roadmap

This technical document will be expanded in small sections:

1. Accounts and authentication.
2. Events and ticket inventory.
3. Reservations and expiration.
4. Payments and Paymob provider integration.
5. Orders, tickets, and reconciliation.
6. Organizer reporting.
7. Audit logging.
8. Email notifications.
9. Celery and infrastructure.
10. Test suite structure.

Separate documentation files will later cover:

- API and Postman testing guide.
- User manual for customers, organizers, and support users.
- Paymob setup and simulation guide.

## Accounts And Authentication

The accounts app owns the custom user model, role definitions, role permission classes, and the authenticated current-user endpoint.

### Files

```text
apps/accounts/models.py
apps/accounts/serializers.py
apps/accounts/permissions.py
apps/accounts/views.py
apps/accounts/tests.py
```

### User Model

The project uses a custom user model:

```python
class User(AbstractUser):
    class Role(models.TextChoices):
        CUSTOMER = "CUSTOMER", "Customer"
        ORGANIZER = "ORGANIZER", "Organizer"
        SUPPORT = "SUPPORT", "Support"

    role = models.CharField(
        max_length=20,
        choices=Role.choices,
        default=Role.CUSTOMER,
    )
```

The model extends Django's `AbstractUser`, so it keeps standard Django user fields such as:

- `username`;
- `password`;
- `email`;
- `first_name`;
- `last_name`;
- `is_active`;
- `is_staff`;
- `is_superuser`.

The custom part is the `role` field.

The custom user model is enabled through:

```python
AUTH_USER_MODEL = "accounts.User"
```

### Roles

The system has three application roles:

| Role | Purpose |
| --- | --- |
| `CUSTOMER` | User who reserves tickets and pays for them |
| `ORGANIZER` | User who owns events and reviews sales reports |
| `SUPPORT` | Internal/support user who can inspect audit logs |

The default role is:

```text
CUSTOMER
```

This means newly created users become customers unless another role is assigned explicitly.

### Role Permissions

Role permissions are implemented in `apps/accounts/permissions.py`.

Available permission classes:

```text
IsCustomer
IsOrganizer
IsSupport
```

Each permission checks two conditions:

1. The request user is authenticated.
2. The request user has the required role.

Example:

```python
class IsOrganizer(BasePermission):
    def has_permission(self, request, view):
        return (
            request.user.is_authenticated
            and request.user.role == User.Role.ORGANIZER
        )
```

These permissions are used by views that need role-specific access, such as:

- customer payment APIs;
- organizer reporting APIs;
- support audit-log APIs.

### JWT Authentication

The project uses Simple JWT.

The authentication classes are configured in `REST_FRAMEWORK`:

```python
REST_FRAMEWORK = {
    "DEFAULT_AUTHENTICATION_CLASSES": (
        "rest_framework_simplejwt.authentication.JWTAuthentication",
    ),
}
```

JWT routes are wired in `config/urls.py`:

```text
POST /api/auth/login/
POST /api/auth/refresh/
```

The login endpoint uses Simple JWT's `TokenObtainPairView`.

The refresh endpoint uses Simple JWT's `TokenRefreshView`.

### Current User Endpoint

The project exposes:

```text
GET /api/auth/me/
```

The view is `MeView`.

It requires authentication:

```python
permission_classes = [IsAuthenticated]
```

It serializes the current request user using `UserSerializer`.

### User Serializer

The user serializer returns only safe profile fields:

```text
id
username
email
first_name
last_name
role
```

All serializer fields are read-only.

This prevents the `/me` endpoint from being used to mutate account state.

### Tests

The accounts test suite covers:

- `IsCustomer` allows customers and rejects non-customers;
- `IsOrganizer` allows organizers and rejects non-organizers;
- `IsSupport` allows support users and rejects non-support users;
- unauthenticated users cannot call `/api/auth/me/`;
- authenticated users can call `/api/auth/me/`;
- valid login credentials return access and refresh tokens;
- invalid login credentials are rejected;
- valid refresh tokens return a new access token.

## Events And Ticket Inventory

The events app owns the event model, ticket type model, event lifecycle rules, organizer ownership rules, and ticket inventory constraints.

At the current project stage, the events app is implemented as model and service-layer domain logic. Public event HTTP routes are not currently wired in `config/urls.py`.

### Files

```text
apps/events/models.py
apps/events/services.py
apps/events/tests.py
```

### Event Model

The `Event` model represents an event owned by an organizer.

Main fields:

| Field | Purpose |
| --- | --- |
| `organizer` | User who owns the event |
| `title` | Event title |
| `description` | Optional event description |
| `status` | Event lifecycle status |
| `starts_at` | Event start datetime |
| `ends_at` | Event end datetime |
| `created_at` | Creation timestamp |
| `updated_at` | Last update timestamp |

Event statuses:

```text
DRAFT
PUBLISHED
```

Default status:

```text
DRAFT
```

The event model has a database check constraint:

```text
ends_at must be greater than starts_at
```

This protects the database from storing invalid event time ranges even if code-level validation is bypassed.

### TicketType Model

The `TicketType` model represents a sellable ticket category for an event.

Main fields:

| Field | Purpose |
| --- | --- |
| `event` | Parent event |
| `name` | Ticket type name |
| `price_cents` | Ticket price stored as integer cents |
| `total_quantity` | Total available quantity for this ticket type |
| `held_quantity` | Quantity currently held by active reservations |
| `sold_quantity` | Quantity already sold through confirmed orders |
| `hold_duration_minutes` | Reservation hold duration |
| `created_at` | Creation timestamp |
| `updated_at` | Last update timestamp |

Available quantity is calculated as:

```text
available_quantity = total_quantity - held_quantity - sold_quantity
```

This property is defined on the model:

```python
@property
def available_quantity(self):
    return (
        self.total_quantity
        - self.held_quantity
        - self.sold_quantity
    )
```

### Ticket Inventory Constraints

The ticket type model protects inventory with database check constraints:

```text
price_cents >= 0
total_quantity > 0
held_quantity >= 0
sold_quantity >= 0
total_quantity >= held_quantity + sold_quantity
hold_duration_minutes > 0
```

These constraints are important because inventory is one of the most sensitive parts of the system.

They prevent invalid states such as:

- negative prices;
- zero or negative total quantity;
- negative held quantity;
- negative sold quantity;
- holding and selling more tickets than the total quantity;
- invalid reservation hold duration.

### Event Service Functions

Event business logic lives in `apps/events/services.py`.

Implemented event functions:

```text
create_event
publish_event
update_event_details
update_event_schedule
delete_event
```

#### create_event

Creates a draft event.

Rules:

- only an organizer can create an event;
- `starts_at` must be before `ends_at`;
- new events start as `DRAFT`.

#### publish_event

Publishes a draft event.

Rules:

- only organizers can publish events;
- the organizer must own the event;
- only `DRAFT` events can be published;
- the event start time must still be in the future.

Publishing changes:

```text
status: DRAFT -> PUBLISHED
```

#### update_event_details

Updates title and description.

Rules:

- only organizers can update events;
- the organizer must own the event.

This function allows detail updates even after publishing.

#### update_event_schedule

Updates start and end times.

Rules:

- only organizers can update event schedules;
- the organizer must own the event;
- only `DRAFT` event schedules can be changed;
- `starts_at` must be before `ends_at`.

Published event schedules cannot be changed.

#### delete_event

Deletes an event.

Rules:

- only organizers can delete events;
- the organizer must own the event;
- only `DRAFT` events can be deleted.

Published events cannot be deleted.

### Ticket Type Service Functions

Implemented ticket type functions:

```text
create_ticket_type
update_ticket_type_name
update_ticket_type_configuration
delete_ticket_type
```

#### create_ticket_type

Creates a ticket type for an event.

Rules:

- only organizers can create ticket types;
- the organizer must own the event;
- ticket types can only be added to `DRAFT` events;
- price cannot be negative;
- total quantity must be greater than zero;
- hold duration must be greater than zero.

#### update_ticket_type_name

Updates a ticket type name.

Rules:

- only organizers can update ticket types;
- the organizer must own the parent event.

The name can be changed independently from the ticket type configuration.

#### update_ticket_type_configuration

Updates ticket type price, total quantity, and hold duration.

Rules:

- only organizers can update ticket types;
- the organizer must own the parent event;
- configuration can only be changed while the event is `DRAFT`;
- price cannot be negative;
- total quantity must be greater than zero;
- hold duration must be greater than zero;
- total quantity cannot be lower than already held plus sold tickets.

This final rule protects inventory when a ticket type already has active reservations or completed sales.

#### delete_ticket_type

Deletes a ticket type.

Rules:

- only organizers can delete ticket types;
- the organizer must own the parent event;
- ticket types cannot be deleted after the event is published.

### Ownership Rules

Organizer ownership is enforced in the service layer.

The common ownership check is:

```text
event.organizer_id == organizer.id
```

For ticket types, ownership is checked through the parent event:

```text
ticket_type.event.organizer_id == organizer.id
```

This prevents one organizer from modifying another organizer's event or ticket configuration.

### Lifecycle Rules

Event lifecycle is intentionally simple:

```text
DRAFT -> PUBLISHED
```

No service currently moves an event back from `PUBLISHED` to `DRAFT`.

The system uses this lifecycle to protect sensitive changes:

- ticket types can only be added to draft events;
- ticket type configuration can only be changed for draft events;
- event schedules can only be changed for draft events;
- draft events can be deleted;
- published events cannot be deleted.

### Tests

The events test suite covers:

- database validation for event time ranges;
- customers cannot create events;
- organizers can create draft events;
- event end time must be after start time;
- owners can publish future draft events;
- customers cannot publish events;
- organizers cannot publish other organizers' events;
- already published events cannot be published again;
- events that have already started cannot be published;
- owners can update event details;
- customers cannot update event details;
- organizers cannot update another organizer's event;
- published event details can still be updated;
- draft event schedules can be updated;
- published event schedules cannot be changed;
- ticket type creation rules;
- ticket type ownership rules;
- ticket type configuration validation;
- ticket type deletion rules;
- draft-only deletion rules for events.

## Reservations And Expiration

The reservations app owns ticket holds, reservation cancellation, logical expiration, and the Celery task that periodically expires due reservations.

At the current project stage, the reservations app is implemented as model, service-layer logic, and background task logic. Public reservation HTTP routes are not currently wired in `config/urls.py`.

### Files

```text
apps/reservations/models.py
apps/reservations/services.py
apps/reservations/tasks.py
apps/reservations/tests.py
```

### Reservation Model

The `Reservation` model represents a customer's temporary hold on tickets.

Main fields:

| Field | Purpose |
| --- | --- |
| `customer` | Customer who owns the reservation |
| `ticket_type` | Ticket type being reserved |
| `quantity` | Number of tickets held |
| `status` | Reservation lifecycle status |
| `expires_at` | Hold expiration timestamp |
| `created_at` | Creation timestamp |
| `updated_at` | Last update timestamp |

Reservation statuses:

```text
ACTIVE
CANCELLED
EXPIRED
CONFIRMED
```

Default status:

```text
ACTIVE
```

The model has a database check constraint:

```text
quantity > 0
```

This prevents invalid zero-ticket or negative-ticket reservations.

### Reservation Indexes

The reservation model defines indexes for expiration queries:

```text
status, expires_at
ticket_type, status, expires_at
```

These indexes support two important query patterns:

1. Find all active reservations that are due for expiration.
2. Find due reservations for one ticket type while processing inventory safely.

### Reservation Service Functions

Reservation business logic lives in `apps/reservations/services.py`.

Implemented functions:

```text
create_reservation
cancel_reservation
expire_reservations_for_ticket_type
```

The internal helper:

```text
_expire_reservations_for_ticket_type_locked
```

is used inside locked transaction sections.

### create_reservation

Creates an active reservation and increases held inventory.

Rules:

- only customers can create reservations;
- quantity must be greater than zero;
- reservations can only be created for published events;
- reservations cannot be created after the event has started;
- expired holds for the same ticket type are released before checking availability;
- requested quantity cannot exceed available quantity.

The reservation expiration time is calculated from the ticket type hold duration:

```text
expires_at = now + ticket_type.hold_duration_minutes
```

Inventory effect:

```text
ticket_type.held_quantity += reservation.quantity
```

Audit effect:

```text
reservation.created
```

### cancel_reservation

Cancels an active reservation and releases held inventory.

Rules:

- only customers can cancel reservations;
- customers can only cancel their own reservations;
- only active reservations can be cancelled;
- expired reservations cannot be cancelled;
- due reservations for the ticket type are expired before cancellation logic continues.

Inventory effect:

```text
ticket_type.held_quantity -= reservation.quantity
```

Status effect:

```text
ACTIVE -> CANCELLED
```

Audit effect:

```text
reservation.cancelled
```

### expire_reservations_for_ticket_type

Expires all due active reservations for one ticket type.

Rules:

- the ticket type row is locked;
- due active reservations for that ticket type are locked;
- all due reservations are marked `EXPIRED`;
- released quantity is subtracted from `held_quantity`;
- audit logs are recorded after the database transaction;
- expiration emails are sent after the database transaction.

Status effect:

```text
ACTIVE -> EXPIRED
```

Inventory effect:

```text
ticket_type.held_quantity -= sum(expired reservation quantities)
```

Audit effect:

```text
reservation.expired
```

Notification effect:

```text
send_reservation_expired_email
```

### Internal Locked Expiration Helper

The helper `_expire_reservations_for_ticket_type_locked` assumes it is called inside a transaction where the ticket type is already locked.

It:

1. Locks due active reservations for the ticket type.
2. Calculates the total released quantity.
3. Updates reservation statuses to `EXPIRED`.
4. Decreases the ticket type `held_quantity`.
5. Returns the expired reservation objects.

This helper is reused by:

- `create_reservation`;
- `cancel_reservation`;
- `expire_reservations_for_ticket_type`.

That design keeps expiration behavior consistent across manual actions and background jobs.

### Concurrency And Inventory Safety

Reservation creation and expiration modify shared ticket inventory.

The service layer protects this using:

```python
transaction.atomic()
select_for_update()
```

The ticket type row is locked before changing `held_quantity`.

This prevents two requests from overselling or over-holding the same ticket type at the same time.

The key inventory formula is:

```text
available_quantity = total_quantity - held_quantity - sold_quantity
```

Before creating a new reservation, the service expires old holds for the same ticket type. This means inventory from expired reservations can be reused immediately.

### Celery Expiration Task

The Celery task is:

```text
apps.reservations.tasks.expire_due_reservations
```

The task:

1. Finds ticket type IDs that have active expired reservations.
2. Processes each ticket type separately.
3. Calls `expire_reservations_for_ticket_type`.
4. Returns the total number of expired reservations.

This task is designed to work with Celery Beat.

The task groups by ticket type so each inventory update is handled safely under the same ticket-type lock used by the service layer.

### Reservation Expiration Timing

Reservation hold duration comes from the ticket type:

```text
ticket_type.hold_duration_minutes
```

This allows different ticket types to have different hold windows.

Example:

```text
General Admission hold duration: 10 minutes
VIP hold duration: 5 minutes
```

### Reservation And Payment Relationship

Payments can only start for active, unexpired reservations.

When payment succeeds normally:

```text
Reservation ACTIVE -> CONFIRMED
held_quantity decreases
sold_quantity increases
```

When a payment succeeds late after expiration or cancellation:

```text
PaymentAttempt SUCCESSFUL
CompensationStatus REQUIRED
No order created
No tickets created
Inventory is not sold
```

This relationship is implemented in the payments service, but it depends on the reservation lifecycle documented here.

### Tests

The reservations test suite covers:

- reservation quantity must be positive;
- organizers cannot create reservations;
- reservation quantity cannot be zero or negative;
- reservations cannot be created for draft events;
- reservations cannot be created after an event has started;
- reservation expiration is calculated from ticket type hold duration;
- creating a reservation increases held quantity;
- insufficient inventory is rejected;
- expired holds are released before new reservation availability is checked;
- expired holds are released even if the new reservation is rejected;
- customers cannot cancel another customer's reservation;
- organizers cannot cancel reservations;
- cancelled reservations cannot be cancelled again;
- active reservations can be cancelled and release inventory;
- expired reservations cannot be cancelled;
- expiration service expires due reservations and releases inventory;
- expiration task expires due reservations through Celery task logic.

