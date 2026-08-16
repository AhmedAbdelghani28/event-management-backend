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

## Payments And Paymob Provider Integration

The payments app owns local payment attempts, Paymob intention creation, simulation mode, checkout URL generation, webhook validation, and payment API views.

This section documents the payment model and provider foundation. The next payment section documents the service workflows in detail.

### Files

```text
apps/payments/models.py
apps/payments/providers/paymob.py
apps/payments/services.py
apps/payments/views.py
apps/payments/tests.py
```

### PaymentAttempt Model

The `PaymentAttempt` model represents one attempt to pay for a reservation.

Main fields:

| Field | Purpose |
| --- | --- |
| `reservation` | Reservation being paid for |
| `idempotency_key` | Client-provided key used to safely retry start-payment requests |
| `merchant_reference` | Internal reference sent to Paymob and used to match webhooks |
| `amount_cents` | Payment amount stored as integer cents |
| `status` | Payment lifecycle status |
| `paymob_intention_id` | Paymob payment intention ID, or simulated intention ID |
| `paymob_client_secret` | Client secret returned by Paymob or simulation |
| `paymob_transaction_id` | Paymob transaction ID from callback |
| `provider_reference` | Additional provider-side reference, usually Paymob order/reference data |
| `compensation_status` | Manual compensation/refund tracking state |
| `compensated_at` | Timestamp for completed compensation |
| `compensation_reference` | External/manual compensation reference |
| `created_at` | Creation timestamp |
| `updated_at` | Last update timestamp |

Payment statuses:

```text
PENDING
SUCCESSFUL
FAILED
```

Default payment status:

```text
PENDING
```

Compensation statuses:

```text
NONE
REQUIRED
COMPLETED
```

Default compensation status:

```text
NONE
```

### PaymentAttempt Constraints

The model has these important constraints:

```text
amount_cents > 0
idempotency_key is unique
merchant_reference is unique
paymob_transaction_id is unique when present
one PENDING payment attempt per reservation
```

The one-pending-attempt rule is implemented with a conditional unique constraint:

```text
reservation must be unique where status = PENDING
```

This allows a reservation to have an old failed attempt and then start a new pending attempt, while still preventing two active payment attempts for the same reservation.

### Why PaymentAttempt Exists Locally

The backend creates a local payment attempt before creating a Paymob intention.

This gives the system:

- an internal payment lifecycle;
- a stable merchant reference;
- idempotent retries;
- a way to match Paymob callbacks to local data;
- a place to store Paymob intention/client secret data;
- a place to store Paymob transaction IDs;
- a place to track compensation if a late successful payment arrives.

### Paymob Provider Module

Paymob-specific HTTP and HMAC behavior lives in:

```text
apps/payments/providers/paymob.py
```

This module intentionally separates provider details from business workflow rules.

Provider classes and functions:

```text
PaymobClient
SimulatedPaymobClient
PaymobPaymentIntention
build_unified_checkout_url
compute_transaction_hmac
verify_transaction_hmac
```

### PaymobPaymentIntention Dataclass

The provider returns a normalized dataclass:

```python
@dataclass(frozen=True)
class PaymobPaymentIntention:
    intention_id: str
    client_secret: str
    raw_response: dict[str, Any]
```

This lets the service layer work with one return type whether the intention comes from real Paymob or from simulation mode.

### PaymobClient

`PaymobClient` is the real HTTP client.

It reads configuration from Django settings:

```text
PAYMOB_SECRET_KEY
PAYMOB_INTEGRATION_ID
PAYMOB_BASE_URL
```

It validates required settings on initialization:

- `PAYMOB_SECRET_KEY` is required;
- `PAYMOB_INTEGRATION_ID` is required.

The real client creates a payment intention by sending:

```http
POST /v1/intention/
Authorization: Token <PAYMOB_SECRET_KEY>
Content-Type: application/json
```

Main payload fields:

```text
amount
currency
payment_methods
items
billing_data
customer
special_reference
extras
```

The service layer sets `special_reference` to the local `merchant_reference`.

That is important because the webhook later uses this reference to find the local `PaymentAttempt`.

### Paymob Client Error Handling

The provider raises `PaymobClientError` when:

- Paymob returns a non-success HTTP response;
- the Paymob response body is not valid JSON;
- the Paymob response does not include `client_secret`;
- the checkout URL cannot be built because required values are missing.

The API view converts provider failures into:

```http
502 Bad Gateway
```

This tells the client that the backend is reachable, but the external payment provider could not start checkout.

### SimulatedPaymobClient

`SimulatedPaymobClient` has the same `create_payment_intention` method shape as the real client, but it does not make network calls.

It returns deterministic simulated data:

```text
intention_id = simulated-<merchant_reference>
client_secret = simulated_client_secret_<merchant_reference>
```

Simulation mode is controlled by:

```env
PAYMOB_SIMULATION_MODE=True
```

Simulation mode is useful when:

- Paymob sandbox onboarding is incomplete;
- the real Paymob integration ID is not active for Intention API;
- local development needs to exercise order finalization without external payment calls;
- demos need a reliable payment success path.

Simulation mode still uses the real backend workflow after checkout creation:

```text
PaymentAttempt -> simulated intention -> simulate success API -> real finalization
```

### Unified Checkout URL

Checkout URL creation is handled by:

```text
build_unified_checkout_url
```

In real Paymob mode, the URL shape is:

```text
<PAYMOB_BASE_URL>/unifiedcheckout/?publicKey=<PAYMOB_PUBLIC_KEY>&clientSecret=<client_secret>
```

In simulation mode, the URL shape is:

```text
http://localhost:8000/payments/simulated-checkout/?clientSecret=<client_secret>&simulated=true
```

The simulated URL is informational. The backend simulation success is performed through:

```text
POST /api/payments/simulate-success/
```

### Paymob HMAC Verification

Paymob webhook verification is handled by:

```text
compute_transaction_hmac
verify_transaction_hmac
```

The HMAC secret comes from:

```text
PAYMOB_HMAC_SECRET
```

The provider computes a SHA-512 HMAC over Paymob's documented transaction fields.

The field list includes:

```text
amount_cents
created_at
currency
error_occured
has_parent_transaction
id
integration_id
is_3d_secure
is_auth
is_capture
is_refunded
is_standalone_payment
is_voided
order.id
owner
pending
source_data.pan
source_data.sub_type
source_data.type
success
```

Important detail:

```text
error_occured
```

is intentionally spelled with one `r` in `occured`, matching Paymob's callback field.

Boolean values are formatted as lowercase strings before hashing:

```text
true
false
```

Missing values are treated as empty strings.

The comparison uses constant-time comparison:

```python
hmac.compare_digest(...)
```

### Payment API Views

Payment views live in:

```text
apps/payments/views.py
```

Currently wired payment routes:

```text
POST /api/payments/start/
POST /api/payments/simulate-success/
GET  /api/payments/status/<payment_attempt_id>/
POST /api/payments/paymob/webhook/
```

View classes:

```text
StartPaymentView
SimulateSuccessfulPaymentView
PaymentStatusView
PaymobWebhookView
```

### StartPaymentView

Route:

```text
POST /api/payments/start/
```

Permission:

```text
IsCustomer
```

Input:

```json
{
  "reservation_id": 1
}
```

Required header:

```http
Idempotency-Key: unique-payment-key
```

Behavior:

1. Loads the reservation.
2. Starts or reuses a local payment attempt.
3. Creates a Paymob or simulated payment intention.
4. Returns checkout information.

### SimulateSuccessfulPaymentView

Route:

```text
POST /api/payments/simulate-success/
```

Permission:

```text
IsCustomer
```

Input:

```json
{
  "payment_attempt_id": 1
}
```

Behavior:

1. Ensures the payment attempt exists.
2. Ensures the customer owns the reservation.
3. Calls the simulation success service.
4. Returns payment status, compensation status, and optional order ID.

### PaymentStatusView

Route:

```text
GET /api/payments/status/<payment_attempt_id>/
```

Permission:

```text
IsCustomer
```

Behavior:

1. Ensures the payment attempt exists.
2. Ensures the customer owns the reservation.
3. Returns payment status and order/ticket data when an order exists.

This endpoint is useful after simulation or real checkout to inspect the final payment result.

### PaymobWebhookView

Route:

```text
POST /api/payments/paymob/webhook/
```

Permission:

```text
AllowAny
```

The webhook is public because Paymob must be able to call it.

Security is handled by HMAC verification:

```text
verify_transaction_hmac
```

If HMAC is invalid:

```http
400 Bad Request
```

If HMAC is valid, the view delegates to:

```text
process_paymob_transaction_webhook
```

Successful webhook processing returns:

```http
202 Accepted
```

## Payment Service Workflows

Payment workflow logic lives in:

```text
apps/payments/services.py
```

The payment service coordinates:

- reservation validation;
- payment attempt creation;
- Paymob intention data building;
- provider client selection;
- failed payment handling;
- successful payment finalization;
- late-success compensation handling;
- simulated successful payments;
- Paymob webhook transaction processing;
- audit and email side effects.

### Transaction Boundary Rule

The most important payment architecture rule is:

```text
Do not call Paymob while a database transaction is open.
```

The start-payment API follows that rule:

```text
StartPaymentView
  -> start_payment_attempt
       creates local PaymentAttempt inside transaction
       transaction closes
  -> create_paymob_payment_intention
       calls Paymob or simulation provider outside transaction
```

This prevents database locks from being held while waiting for an external HTTP request.

### start_payment_attempt

Function:

```text
start_payment_attempt
```

Purpose:

```text
Create or reuse a local pending PaymentAttempt for a reservation.
```

Validation before creation:

- user must be a customer;
- customer must own the reservation;
- idempotency key is required;
- payment amount is calculated from reservation quantity and ticket price;
- an existing idempotent request with the same reservation and amount returns the existing attempt;
- reusing the same idempotency key for a different reservation or amount is rejected.

Payment amount formula:

```text
amount_cents = reservation.quantity * reservation.ticket_type.price_cents
```

Inside the database transaction:

1. Lock the ticket type row.
2. Lock the reservation row.
3. Confirm reservation is `ACTIVE`.
4. Confirm reservation is not expired.
5. Confirm there is no existing pending payment attempt for the reservation.
6. Create a new `PaymentAttempt`.

Created payment attempt fields:

```text
reservation
idempotency_key
merchant_reference
amount_cents
status = PENDING
```

Merchant references use this shape:

```text
pay_<uuid>
```

After the transaction closes, the service records:

```text
payment.attempt.started
```

### Idempotency Behavior

The payment start flow supports safe retries.

If the same idempotency key is used with the same reservation and same amount:

```text
return existing PaymentAttempt
```

If the same idempotency key is used with a different reservation or different amount:

```text
raise ValidationError
```

This protects the API from duplicate client retries while preventing accidental key reuse across different payment requests.

### build_paymob_payment_intention_data

Function:

```text
build_paymob_payment_intention_data
```

Purpose:

```text
Convert a local PaymentAttempt into the payload needed by PaymobClient.
```

Output fields:

```text
amount_cents
currency
merchant_reference
billing_data
customer
items
extras
```

The customer email is required for Paymob checkout.

If `first_name` is missing, the service uses the username.

If `last_name` is missing, the service uses:

```text
Customer
```

The Paymob item name is built from:

```text
<event title> - <ticket type name>
```

The `extras` object includes local references:

```text
payment_attempt_id
reservation_id
ticket_type_id
event_id
```

These references help with debugging and provider-side traceability.

### create_paymob_payment_intention

Function:

```text
create_paymob_payment_intention
```

Purpose:

```text
Create or reuse Paymob checkout information for a pending PaymentAttempt.
```

Rules:

- only pending payment attempts can create intentions;
- if a client secret already exists, return it instead of creating another intention;
- if an intention ID exists without a client secret, reject the request;
- use injected client when provided by tests;
- use simulated client when `PAYMOB_SIMULATION_MODE=True`;
- otherwise use the real `PaymobClient`.

After the provider returns an intention, the service stores:

```text
paymob_intention_id
paymob_client_secret
```

This makes payment checkout creation idempotent after the first successful provider response.

### mark_payment_attempt_failed

Function:

```text
mark_payment_attempt_failed
```

Purpose:

```text
Mark a pending payment attempt as failed.
```

Rules:

- if the attempt is already `FAILED`, return it unchanged;
- only `PENDING` attempts can be marked failed;
- successful attempts cannot be marked failed.

Inside the transaction:

1. Lock the payment attempt row.
2. Validate current status.
3. Set status to `FAILED`.

After the transaction closes:

```text
send_payment_failed_email
```

Email failures are swallowed so notification problems do not break payment state transitions.

### Normal Successful Payment Finalization

Function:

```text
finalize_successful_payment
```

Purpose:

```text
Turn a successful provider transaction into confirmed reservation inventory,
an order, tickets, and reconciliation.
```

Inside the transaction, the service locks:

```text
TicketType
Reservation
PaymentAttempt
```

For a normal successful payment, the service:

1. Confirms the payment attempt is pending.
2. Confirms reservation is active and unexpired.
3. Confirms held inventory is enough.
4. Moves inventory from held to sold.
5. Marks reservation as `CONFIRMED`.
6. Marks payment attempt as `SUCCESSFUL`.
7. Stores Paymob transaction ID.
8. Stores provider reference.
9. Creates order, tickets, and reconciliation row.

Inventory transition:

```text
held_quantity -= reservation.quantity
sold_quantity += reservation.quantity
```

Reservation transition:

```text
ACTIVE -> CONFIRMED
```

Payment transition:

```text
PENDING -> SUCCESSFUL
```

Compensation status remains:

```text
NONE
```

### Successful Callback Idempotency

If the same successful Paymob transaction is received again:

```text
return existing order
```

If the payment attempt is already successful with a different Paymob transaction ID:

```text
raise ValidationError
```

This prevents duplicate callbacks from creating duplicate orders or tickets.

### Late Successful Payment Compensation

Late successful payment means Paymob says the payment succeeded, but the reservation is no longer valid for normal confirmation.

Compensation is required when the reservation is:

```text
CANCELLED
EXPIRED
ACTIVE but already past expires_at
```

In this case, the service:

1. Locks ticket type, reservation, and payment attempt.
2. If the reservation is active but expired, expires it and releases held inventory.
3. Marks payment attempt as `SUCCESSFUL`.
4. Sets compensation status to `REQUIRED`.
5. Does not create an order.
6. Does not create tickets.
7. Does not increase sold inventory.

Result:

```text
PaymentAttempt SUCCESSFUL
CompensationStatus REQUIRED
Order: none
Tickets: none
```

This protects inventory correctness while preserving the financial fact that Paymob reported a successful payment.

### simulate_successful_paymob_payment

Function:

```text
simulate_successful_paymob_payment
```

Purpose:

```text
Run successful payment finalization without a real Paymob callback.
```

Rules:

- `PAYMOB_SIMULATION_MODE` must be enabled;
- the payment attempt must already have a simulated client secret;
- the function uses the real `finalize_successful_payment` workflow.

Simulated transaction ID shape:

```text
simulated-txn-<merchant_reference>
```

Provider reference:

```text
simulated-paymob-success
```

Because simulation uses real finalization, it still creates real:

- order;
- tickets;
- reconciliation row;
- audit logs;
- email notifications.

### process_paymob_transaction_webhook

Function:

```text
process_paymob_transaction_webhook
```

Purpose:

```text
Process a verified Paymob transaction callback.
```

The view verifies HMAC before this service is called.

The service supports Paymob payloads where the transaction is:

```text
payload["obj"]
```

or the payload itself.

It finds the local payment attempt through the merchant reference.

Supported merchant reference locations:

```text
order.merchant_order_id
order.special_reference
transaction.merchant_order_id
transaction.special_reference
```

Before processing status, the service validates:

- callback amount equals local payment amount;
- callback integration ID equals `PAYMOB_INTEGRATION_ID`.

### Webhook Success Criteria

A transaction is treated as successful when:

```text
success is True
pending is False
is_refunded is not True
is_voided is not True
```

Successful transaction behavior:

```text
finalize_successful_payment
record paymob.webhook.success audit log
return processed=True
```

### Webhook Failure Criteria

A transaction is treated as failed when:

```text
success is False
pending is False
```

Failed transaction behavior:

```text
mark_payment_attempt_failed
record paymob.webhook.failed audit log
return processed=True
```

### Ignored Webhook Criteria

Callbacks that are neither final success nor final failure are ignored.

Example:

```text
pending transaction callback
```

Ignored transaction behavior:

```text
record paymob.webhook.ignored audit log
return processed=False
```

### Payment Service Tests

The payments test suite covers:

- payment amount must be positive;
- one pending payment attempt per reservation;
- failed attempts do not block retry;
- idempotency key uniqueness;
- merchant reference uniqueness;
- Paymob transaction ID uniqueness;
- only customers can start payments;
- customers cannot pay for another customer's reservation;
- cancelled reservations cannot start payment;
- expired reservations cannot start payment;
- payment amount is calculated from reservation quantity and ticket price;
- idempotency key is required;
- same idempotency key and same request returns existing attempt;
- same idempotency key with different amount is rejected;
- same idempotency key with different reservation is rejected;
- second pending attempt is rejected;
- retry after failed attempt is allowed;
- pending payment can be marked failed;
- failed marking is idempotent;
- pending payment can succeed;
- failed or already successful payment cannot succeed incorrectly;
- held inventory moves to sold inventory on success;
- insufficient held inventory is rejected;
- successful payment updates provider fields;
- successful payment creates order, tickets, and reconciliation;
- simulated payment confirms purchase;
- simulation requires simulation mode;
- duplicate successful callbacks are idempotent;
- different transaction ID after success is rejected;
- late successful payment can require compensation;
- cancelled and expired reservations require compensation;
- active but expired reservations require compensation;
- late success can expire an active expired reservation and release hold;
- compensation flow does not create orders;
- Paymob intention data is built correctly;
- Paymob intention creation updates payment attempt fields;
- simulation mode uses `SimulatedPaymobClient`;
- existing client secret is reused;
- start payment API creates checkout data;
- simulate success API finalizes payment;
- payment status API returns order and ticket data;
- Paymob HMAC uses documented field order;
- Paymob webhook success finalizes payment;
- Paymob webhook pending callback is ignored;
- Paymob webhook failure marks payment failed;
- Paymob webhook rejects amount mismatch;
- Paymob webhook rejects wrong integration;
- Paymob webhook rejects invalid HMAC.

## Orders, Tickets, And Reconciliation

The orders app owns confirmed orders, generated tickets, organizer sales reporting, CSV exports, and PDF exports.

The reconciliation app owns reconciliation records linked to orders.

Orders are not created directly by customers. They are created by the payment success workflow after a successful payment is finalized.

### Files

```text
apps/orders/models.py
apps/orders/services.py
apps/orders/reports.py
apps/orders/views.py
apps/orders/tests.py
apps/reconciliation/models.py
apps/reconciliation/tests.py
```

### Order Model

The `Order` model represents a confirmed purchase.

Main fields:

| Field | Purpose |
| --- | --- |
| `reservation` | One-to-one link to the confirmed reservation |
| `payment_attempt` | One-to-one link to the successful payment attempt |
| `status` | Order lifecycle status |
| `gross_amount_cents` | Full customer payment amount |
| `platform_fee_cents` | Platform fee retained by the system |
| `organizer_net_cents` | Net amount owed to the organizer |
| `created_at` | Creation timestamp |
| `updated_at` | Last update timestamp |

Order statuses:

```text
CONFIRMED
REFUNDED
```

Default status:

```text
CONFIRMED
```

### Order Constraints

The order model has database constraints for financial correctness:

```text
gross_amount_cents > 0
platform_fee_cents >= 0
organizer_net_cents >= 0
gross_amount_cents = platform_fee_cents + organizer_net_cents
```

The balance constraint is important because the order stores money split fields.

It guarantees:

```text
customer paid amount = platform fee + organizer net amount
```

### Ticket Model

The `Ticket` model represents an individual issued ticket.

Main fields:

| Field | Purpose |
| --- | --- |
| `order` | Order that created the ticket |
| `ticket_type` | Ticket type purchased |
| `code` | Unique ticket code |
| `status` | Ticket lifecycle status |
| `created_at` | Creation timestamp |
| `updated_at` | Last update timestamp |

Ticket statuses:

```text
ACTIVE
CANCELLED
```

Default status:

```text
ACTIVE
```

Ticket codes are unique.

Generated ticket code shape:

```text
ticket_<uuid>
```

### Reconciliation Model

The `Reconciliation` model tracks whether an order has been matched against provider/settlement data.

Main fields:

| Field | Purpose |
| --- | --- |
| `order` | One-to-one link to the order |
| `status` | Reconciliation state |
| `provider_transaction_id` | Provider transaction ID used during reconciliation |
| `provider_amount_cents` | Provider-side amount used during reconciliation |
| `last_checked_at` | Last reconciliation check timestamp |
| `created_at` | Creation timestamp |
| `updated_at` | Last update timestamp |

Reconciliation statuses:

```text
NOT_RECONCILED
RECONCILED
MISMATCH
```

Default status:

```text
NOT_RECONCILED
```

The reconciliation model has a constraint:

```text
provider_amount_cents is null or provider_amount_cents >= 0
```

### Order Service Functions

Order service logic lives in:

```text
apps/orders/services.py
```

Important functions:

```text
calculate_order_amounts
_create_order_for_successful_payment
get_organizer_order_summary
get_organizer_order_details
```

### calculate_order_amounts

Purpose:

```text
Calculate gross amount, platform fee, and organizer net amount.
```

Platform fee setting:

```text
PLATFORM_FEE_CENTS = 500
```

Formula:

```text
platform_fee_cents = min(PLATFORM_FEE_CENTS, gross_amount_cents)
organizer_net_cents = gross_amount_cents - platform_fee_cents
```

The fee is capped at the gross amount so organizer net never becomes negative.

Example:

```text
gross_amount_cents = 7500
platform_fee_cents = 500
organizer_net_cents = 7000
```

Small amount example:

```text
gross_amount_cents = 300
platform_fee_cents = 300
organizer_net_cents = 0
```

### _create_order_for_successful_payment

Purpose:

```text
Create the order, tickets, reconciliation record, audit log, and confirmation email
after a successful payment.
```

This function is called from the payment success workflow.

It expects the reservation/payment state to already be valid and locked by the payment service.

Steps:

1. Calculate order amounts.
2. Create an `Order` with status `CONFIRMED`.
3. Create one `Ticket` per reserved quantity.
4. Create a `Reconciliation` row with status `NOT_RECONCILED`.
5. Record `order.created` audit log.
6. Send order confirmation email.
7. Return the created order.

Ticket creation count:

```text
number of tickets = reservation.quantity
```

If the customer bought two tickets, two `Ticket` rows are created.

### Order Creation Side Effects

Successful order creation also creates:

```text
Ticket rows
Reconciliation row
AuditLog row
Email notification
```

Audit action:

```text
order.created
```

Notification function:

```text
send_order_confirmed_email
```

Email failures are swallowed so order creation is not rolled back because of email delivery problems.

### Organizer Order Scope

Organizer report services scope orders through the event owner relationship:

```text
Order
  -> Reservation
    -> TicketType
      -> Event
        -> Organizer
```

The filter is:

```text
reservation__ticket_type__event__organizer = organizer
```

This prevents organizers from seeing orders for events they do not own.

### Organizer Summary Report

Function:

```text
get_organizer_order_summary
```

Returns:

```text
order_count
ticket_count
gross_amount_cents
platform_fee_cents
organizer_net_cents
```

The summary uses aggregate database queries for money totals:

```text
Count
Sum
```

If a money sum is null because there are no matching orders, it is returned as:

```text
0
```

### Organizer Detail Report

Function:

```text
get_organizer_order_details
```

Returns one dictionary per order.

Main fields:

```text
order_id
order_status
created_at
event_id
event_title
ticket_type_id
ticket_type_name
customer_id
customer_username
quantity
ticket_count
gross_amount_cents
platform_fee_cents
organizer_net_cents
payment_attempt_id
payment_status
merchant_reference
```

The query uses:

```text
select_related
prefetch_related
```

to avoid unnecessary database queries while building report rows.

Rows are ordered by:

```text
created_at descending
id descending
```

### Report Filters

Organizer report services and views support:

```text
created_at_from
created_at_to
event_id
```

Date filters use order creation time:

```text
Order.created_at
```

`created_at_from` means:

```text
created_at >= created_at_from
```

`created_at_to` means:

```text
created_at <= created_at_to
```

`event_id` means:

```text
reservation.ticket_type.event_id = event_id
```

### Report Filter Parsing

Report filter parsing happens in:

```text
_parse_order_report_filters
```

Datetime filters must be valid ISO 8601 datetimes.

If a datetime is naive, the view makes it timezone-aware.

Invalid datetime filters return:

```http
400 Bad Request
```

Invalid event IDs return:

```http
400 Bad Request
```

### Organizer Report APIs

Order report views live in:

```text
apps/orders/views.py
```

Currently wired routes:

```text
GET /api/orders/organizer/summary/
GET /api/orders/organizer/details/
GET /api/orders/organizer/details.csv
GET /api/orders/organizer/details.pdf
```

All organizer report views require:

```text
IsOrganizer
```

### OrganizerOrderSummaryView

Route:

```text
GET /api/orders/organizer/summary/
```

Purpose:

```text
Return aggregate sales metrics for the authenticated organizer.
```

Optional query parameters:

```text
created_at_from
created_at_to
event_id
```

### OrganizerOrderDetailsView

Route:

```text
GET /api/orders/organizer/details/
```

Purpose:

```text
Return detailed order rows for the authenticated organizer.
```

Optional query parameters:

```text
created_at_from
created_at_to
event_id
```

Response shape:

```json
{
  "results": []
}
```

### OrganizerOrderDetailsCsvView

Route:

```text
GET /api/orders/organizer/details.csv
```

Purpose:

```text
Download organizer order details as CSV.
```

Content type:

```text
text/csv
```

Filename:

```text
organizer-order-details.csv
```

CSV columns:

```text
order_id
order_status
created_at
event_id
event_title
ticket_type_id
ticket_type_name
customer_id
customer_username
quantity
ticket_count
gross_amount_cents
platform_fee_cents
organizer_net_cents
payment_attempt_id
payment_status
merchant_reference
```

### OrganizerOrderDetailsPdfView

Route:

```text
GET /api/orders/organizer/details.pdf
```

Purpose:

```text
Download organizer order details as PDF.
```

Content type:

```text
application/pdf
```

Filename:

```text
organizer-order-details.pdf
```

PDF generation uses ReportLab in:

```text
apps/orders/reports.py
```

The PDF uses a landscape letter page and table layout.

### Order And Reconciliation Tests

The order and reconciliation tests cover:

- order gross amount must be positive;
- platform fee cannot be negative;
- organizer net amount cannot be negative;
- order amounts must balance;
- ticket code must be unique;
- ticket code generation;
- fixed platform fee calculation;
- platform fee capping at gross amount;
- successful payment order creation creates order, tickets, and reconciliation;
- organizer summary is scoped to the authenticated organizer;
- organizer summary supports created-at filters;
- organizer summary supports event ID filters;
- organizer details are scoped to the authenticated organizer;
- organizer can view sales summary through the API;
- organizer summary API accepts created-at filters;
- organizer summary API accepts event ID filters;
- organizer can view order details through the API;
- organizer can export order details as CSV;
- organizer can export order details as PDF;
- PDF report builder returns PDF bytes;
- reconciliation provider amount cannot be negative.

## Audit Logging

The audit app records important operational activity in the system.

It supports two kinds of audit entries:

1. Generic API write-request logs from middleware.
2. Explicit domain-event logs from service-layer workflows.

Audit logging is important because reservations, payments, orders, webhooks, and notifications need traceability.

### Files

```text
apps/audit/models.py
apps/audit/services.py
apps/audit/middleware.py
apps/audit/views.py
apps/audit/tests.py
```

### AuditLog Model

The `AuditLog` model stores one audit event.

Main fields:

| Field | Purpose |
| --- | --- |
| `actor` | User who caused the action, nullable for system/provider actions |
| `action` | Event name |
| `target_type` | Target model label |
| `target_id` | Target object ID |
| `metadata` | JSON details about the event |
| `request_method` | HTTP method when request context exists |
| `request_path` | HTTP path when request context exists |
| `ip_address` | Client IP address when request context exists |
| `user_agent` | User agent when request context exists |
| `created_at` | Audit timestamp |

The actor uses:

```text
on_delete=SET_NULL
```

This keeps audit logs even if a user is deleted.

### AuditLog Indexes

The audit model has indexes for common lookup patterns:

```text
actor, created_at
action, created_at
target_type, target_id
```

These support:

- finding actions by user;
- finding actions by action name;
- finding history for a target object.

### record_audit_log

Audit creation is centralized in:

```text
record_audit_log
```

The function accepts:

```text
actor
action
target
target_type
target_id
metadata
request
```

If a `target` object is passed, the service automatically derives:

```text
target_type = <app_label>.<ModelName>
target_id = <object pk>
```

Example:

```text
payments.PaymentAttempt
orders.Order
reservations.Reservation
```

If a request is passed, the service records:

```text
request method
request path
IP address
user agent
```

IP address is read from:

```text
HTTP_X_FORWARDED_FOR
```

when present, otherwise:

```text
REMOTE_ADDR
```

### AuditLogMiddleware

The middleware is:

```text
apps.audit.middleware.AuditLogMiddleware
```

It is installed in `MIDDLEWARE` after Django authentication middleware.

That placement matters because the middleware needs access to:

```text
request.user
```

The middleware logs API write requests:

```text
POST
PUT
PATCH
DELETE
```

It only logs paths starting with:

```text
/api/
```

The generic action name is:

```text
api.<lowercase method>
```

Examples:

```text
api.post
api.put
api.patch
api.delete
```

The middleware metadata includes:

```text
status_code
```

### Skipped Middleware Paths

The Paymob webhook route is skipped by generic middleware logging:

```text
/api/payments/paymob/webhook/
```

This route has dedicated webhook audit events:

```text
paymob.webhook.success
paymob.webhook.failed
paymob.webhook.ignored
```

Skipping generic middleware logging avoids noisy duplicate audit entries for provider callbacks.

### Domain Audit Actions

Service-layer workflows create explicit audit logs for business events.

Implemented domain actions include:

```text
reservation.created
reservation.cancelled
reservation.expired
payment.attempt.started
paymob.webhook.success
paymob.webhook.failed
paymob.webhook.ignored
order.created
notification.order_confirmation.sent
notification.order_confirmation.skipped
notification.payment_failed.sent
notification.payment_failed.skipped
notification.reservation_expired.sent
notification.reservation_expired.skipped
```

These actions are more meaningful than generic HTTP logs because they describe the business event that happened.

### Audit Log API

Audit logs are exposed through:

```text
GET /api/audit/logs/
```

View:

```text
AuditLogListView
```

Permission:

```text
IsSupport
```

Only support users can list audit logs.

The API returns the latest 100 audit logs ordered by:

```text
created_at descending
id descending
```

Response shape:

```json
{
  "results": [
    {
      "id": 1,
      "actor_id": 1,
      "actor_username": "support",
      "action": "api.post",
      "target_type": "",
      "target_id": "",
      "metadata": {
        "status_code": 201
      },
      "request_method": "POST",
      "request_path": "/api/payments/start/",
      "ip_address": "127.0.0.1",
      "created_at": "2026-08-16T12:00:00Z"
    }
  ]
}
```

### Audit Logging Tests

The audit test suite covers:

- audit log creation;
- recording target metadata automatically from model objects;
- recording request method, path, IP address, and user agent;
- middleware logs authenticated API write requests;
- middleware does not log API read requests;
- support users can list audit logs;
- customers cannot list audit logs.

## Email Notifications

The notifications app centralizes customer email notifications.

It uses Django's built-in email framework and records audit logs for sent or skipped notifications.

### Files

```text
apps/notifications/services.py
apps/notifications/tests.py
```

The notifications app currently has no database models and no public HTTP views.

### Email Settings

Email configuration is loaded from environment variables in `config/settings/base.py`.

Supported settings:

```text
EMAIL_BACKEND
EMAIL_HOST
EMAIL_PORT
EMAIL_HOST_USER
EMAIL_HOST_PASSWORD
EMAIL_USE_TLS
DEFAULT_FROM_EMAIL
```

Default local email backend:

```text
django.core.mail.backends.console.EmailBackend
```

This backend prints outgoing emails to the terminal.

Default sender:

```text
Event Management <no-reply@example.com>
```

### send_notification_email

Function:

```text
send_notification_email
```

Purpose:

```text
Send a plain text email using Django's send_mail helper.
```

Inputs:

```text
subject
message
recipient_list
```

The function uses:

```text
settings.DEFAULT_FROM_EMAIL
```

as the sender.

It calls Django's `send_mail` with:

```text
fail_silently=False
```

This means direct email failures raise exceptions.

Higher-level workflows catch those exceptions where needed so core payment/order/reservation state is not broken by email delivery issues.

### Order Confirmation Email

Function:

```text
send_order_confirmed_email
```

Triggered by:

```text
apps.orders.services._create_order_for_successful_payment
```

Sent when:

```text
a successful payment creates an order
```

Recipient:

```text
reservation.customer.email
```

Subject shape:

```text
Order confirmed: <event title>
```

Message includes:

- order ID;
- event title;
- ticket quantity;
- total paid amount in cents.

Audit actions:

```text
notification.order_confirmation.sent
notification.order_confirmation.skipped
```

### Payment Failed Email

Function:

```text
send_payment_failed_email
```

Triggered by:

```text
apps.payments.services.mark_payment_attempt_failed
```

Sent when:

```text
a pending payment attempt becomes FAILED
```

Recipient:

```text
payment_attempt.reservation.customer.email
```

Subject shape:

```text
Payment failed: <event title>
```

Message includes:

- event title;
- reservation ID;
- instruction to try again while the reservation is still active.

Audit actions:

```text
notification.payment_failed.sent
notification.payment_failed.skipped
```

### Reservation Expired Email

Function:

```text
send_reservation_expired_email
```

Triggered by:

```text
apps.reservations.services.expire_reservations_for_ticket_type
```

Sent when:

```text
an active reservation expires and held inventory is released
```

Recipient:

```text
reservation.customer.email
```

Subject shape:

```text
Reservation expired: <event title>
```

Message includes:

- reservation ID;
- event title;
- note that held tickets were released.

Audit actions:

```text
notification.reservation_expired.sent
notification.reservation_expired.skipped
```

### Missing Email Behavior

If the customer has no email address, notification services do not attempt to send email.

Instead they:

1. Record a skipped notification audit log.
2. Return `0`.

Skipped metadata includes:

```json
{
  "reason": "missing_customer_email"
}
```

This makes missing-email cases visible in audit logs without breaking the business workflow.

### Email Failure Handling

Notification functions can raise exceptions because `send_mail` uses:

```text
fail_silently=False
```

The workflows that call notifications catch exceptions:

```text
order confirmation after order creation
payment failed after marking payment failed
reservation expired after expiration transaction
```

This means:

- payment state is not rolled back because email failed;
- order creation is not rolled back because email failed;
- reservation expiration is not rolled back because email failed.

### Notification Tests

The notification test suite covers:

- generic email sending through `send_notification_email`;
- order confirmation email sending;
- payment failed email sending;
- reservation expired email sending.

## Celery And Infrastructure

The project uses Docker Compose for local infrastructure and Celery for background processing.

The main background workflow is reservation expiration.

### Files

```text
Dockerfile
compose.yaml
config/celery.py
config/settings/base.py
apps/reservations/tasks.py
```

### Dockerfile

The Docker image is based on:

```text
python:3.12-slim
```

Important Dockerfile behavior:

```text
PYTHONDONTWRITEBYTECODE=1
PYTHONUNBUFFERED=1
WORKDIR=/app
pip install -r requirements/base.txt
create non-root app user
copy project files into image
run as app user
expose port 8000
```

Default container command:

```bash
python manage.py runserver 0.0.0.0:8000
```

The same image is reused for:

- Django API service;
- Celery worker service;
- Celery Beat service.

### Docker Compose Services

`compose.yaml` defines five services:

```text
api
worker
beat
db
rabbitmq
```

### api Service

Purpose:

```text
Run the Django development server.
```

Port mapping:

```text
8000:8000
```

The service uses `.env` and overrides container-internal service hostnames:

```text
POSTGRES_HOST=db
POSTGRES_PORT=5432
RABBITMQ_HOST=rabbitmq
RABBITMQ_PORT=5672
```

It waits for healthy:

- PostgreSQL;
- RabbitMQ.

### worker Service

Purpose:

```text
Run Celery workers.
```

Command:

```bash
celery -A config worker --loglevel=info --concurrency=2
```

The worker uses the same application image and environment pattern as the API service.

It processes tasks discovered from installed Django apps.

### beat Service

Purpose:

```text
Run Celery Beat scheduler.
```

Command:

```bash
celery -A config beat --loglevel=info --schedule=/tmp/celerybeat-schedule
```

The Beat service schedules periodic tasks and sends them to RabbitMQ.

### db Service

Purpose:

```text
Run PostgreSQL.
```

Image:

```text
postgres:17.10
```

Environment variables:

```text
POSTGRES_DB
POSTGRES_USER
POSTGRES_PASSWORD
```

Port mapping:

```text
${POSTGRES_PORT}:5432
```

Persistent volume:

```text
postgres_data
```

Healthcheck:

```bash
pg_isready -U ${POSTGRES_USER} -d ${POSTGRES_DB}
```

### rabbitmq Service

Purpose:

```text
Run RabbitMQ broker and management UI.
```

Image:

```text
rabbitmq:4.2.9-management
```

Environment variables:

```text
RABBITMQ_DEFAULT_USER
RABBITMQ_DEFAULT_PASS
```

Port mappings:

```text
${RABBITMQ_PORT}:5672
${RABBITMQ_MANAGEMENT_PORT}:15672
```

Persistent volume:

```text
rabbitmq_data
```

Healthcheck:

```bash
rabbitmq-diagnostics -q ping
```

### Celery Application

Celery is configured in:

```text
config/celery.py
```

The module sets the default Django settings module:

```text
config.settings.development
```

The Celery app name is:

```text
event_management
```

Celery loads settings using the `CELERY_` namespace:

```python
app.config_from_object(
    "django.conf:settings",
    namespace="CELERY",
)
```

Tasks are discovered automatically:

```python
app.autodiscover_tasks()
```

This allows task modules such as:

```text
apps/reservations/tasks.py
```

to be discovered without manually registering each task.

### Celery Broker

The broker is RabbitMQ.

The broker URL is built from:

```text
RABBITMQ_USER
RABBITMQ_PASSWORD
RABBITMQ_HOST
RABBITMQ_PORT
```

Broker URL shape:

```text
amqp://<user>:<password>@<host>:<port>//
```

The username and password are URL-escaped before being inserted into the broker URL.

### Celery Serialization

Celery settings:

```text
CELERY_TASK_IGNORE_RESULT = True
CELERY_TASK_SERIALIZER = "json"
CELERY_ACCEPT_CONTENT = ["json"]
```

This means:

- task results are not stored;
- tasks are serialized as JSON;
- workers only accept JSON payloads.

### Celery Beat Schedule

The periodic task schedule is defined in `config/settings/base.py`.

Current schedule:

```python
CELERY_BEAT_SCHEDULE = {
    "expire-due-reservations": {
        "task": "apps.reservations.tasks.expire_due_reservations",
        "schedule": 60.0,
    },
}
```

This means Celery Beat queues reservation expiration every:

```text
60 seconds
```

### Reservation Expiration Task

Task:

```text
apps.reservations.tasks.expire_due_reservations
```

Purpose:

```text
Find active reservations whose expiration time has passed and expire them safely.
```

The task:

1. Reads the current time.
2. Finds distinct ticket type IDs with due active reservations.
3. Processes each ticket type through `expire_reservations_for_ticket_type`.
4. Returns the total expired count.

The actual inventory-safe work lives in the reservation service layer.

This keeps task code small and reuses the same tested business logic used elsewhere.

### Local Infrastructure URLs

Default local URLs:

```text
Django API: http://localhost:8000/
RabbitMQ Management: http://localhost:15672/
```

RabbitMQ login uses:

```text
RABBITMQ_USER
RABBITMQ_PASSWORD
```

from `.env`.

### Running Infrastructure

Start all services:

```bash
docker compose up --build
```

Run migrations in the API container:

```bash
docker compose exec api python manage.py migrate
```

Run tests in the API container:

```bash
docker compose exec api python manage.py test
```

Run the reservation expiration task manually from Django shell if needed:

```python
from apps.reservations.tasks import expire_due_reservations

expired_count = expire_due_reservations.run()
```

### Infrastructure Tests

Infrastructure behavior is mainly tested through application tests:

- reservation expiration service tests;
- reservation expiration task tests;
- payment/order workflow tests that depend on reservation state;
- full Django test suite.

The Docker and RabbitMQ integration was also verified manually during development by running the API, worker, beat, PostgreSQL, and RabbitMQ services together.

## Test Suite Structure

The project has a broad Django test suite covering model constraints, service-layer business rules, API behavior, provider behavior, exports, audit logging, notifications, and background task behavior.

Latest known full-suite checkpoint:

```text
176 tests passed
```

### Test Files

Test files are organized by Django app:

```text
apps/accounts/tests.py
apps/events/tests.py
apps/reservations/tests.py
apps/payments/tests.py
apps/orders/tests.py
apps/reconciliation/tests.py
apps/audit/tests.py
apps/notifications/tests.py
```

### Test Types

The suite mainly uses:

```text
django.test.TestCase
rest_framework.test.APITestCase
```

`TestCase` is used for:

- model constraints;
- service-layer behavior;
- domain workflow rules;
- task behavior;
- report helper behavior;
- notification services.

`APITestCase` is used for:

- authenticated API requests;
- role-based endpoint access;
- API response status codes;
- API response payloads;
- CSV and PDF export endpoints;
- webhook endpoint behavior.

### Accounts Tests

File:

```text
apps/accounts/tests.py
```

Test classes:

```text
IsCustomerPermissionTests
IsOrganizerPermissionTests
IsSupportPermissionTests
MeEndpointTests
JwtLoginEndpointTests
JwtRefreshEndpointTests
```

Coverage:

- role permission classes;
- JWT login;
- JWT refresh;
- authenticated `/api/auth/me/`;
- rejection of unauthenticated `/api/auth/me/`.

### Events Tests

File:

```text
apps/events/tests.py
```

Test classes:

```text
EventModelTests
EventServiceTests
TicketTypeModelTests
TicketTypeServiceTests
```

Coverage:

- event time constraints;
- event creation;
- event publishing;
- organizer ownership rules;
- draft/published lifecycle rules;
- ticket type creation;
- ticket type updates;
- ticket inventory constraints;
- ticket type deletion rules.

### Reservations Tests

File:

```text
apps/reservations/tests.py
```

Test classes:

```text
ReservationModelTests
ReservationServiceTests
ReservationCancellationServiceTests
ReservationExpirationServiceTests
ReservationExpirationTaskTests
```

Coverage:

- reservation quantity constraint;
- reservation creation rules;
- published-event requirement;
- event-start validation;
- held inventory updates;
- insufficient inventory rejection;
- expired hold release;
- cancellation rules;
- expiration service;
- Celery expiration task.

### Payments Tests

File:

```text
apps/payments/tests.py
```

Test classes:

```text
PaymentAttemptModelTests
PaymentServiceTests
PaymobClientTests
PaymobPaymentIntentionDataTests
CreatePaymobPaymentIntentionTests
StartPaymentApiTests
SimulateSuccessfulPaymentApiTests
PaymentStatusApiTests
PaymobWebhookTests
```

Coverage:

- payment attempt model constraints;
- idempotency key behavior;
- merchant reference behavior;
- pending/failed/successful lifecycle rules;
- failed payment retry behavior;
- successful payment finalization;
- late success compensation;
- Paymob provider client;
- simulated Paymob provider;
- HMAC calculation;
- webhook processing;
- payment start API;
- simulated success API;
- payment status API.

### Orders Tests

File:

```text
apps/orders/tests.py
```

Test classes:

```text
OrderModelTests
OrderReportTests
TicketModelTests
OrderServiceTests
OrganizerOrderSummaryApiTests
OrganizerOrderDetailsApiTests
OrganizerOrderDetailsCsvApiTests
OrganizerOrderDetailsPdfApiTests
```

Coverage:

- order amount constraints;
- ticket code uniqueness;
- ticket code generation;
- order amount calculation;
- platform fee capping;
- order/ticket/reconciliation creation;
- organizer report scoping;
- date filters;
- event ID filters;
- JSON report APIs;
- CSV export API;
- PDF export API.

### Reconciliation Tests

File:

```text
apps/reconciliation/tests.py
```

Test class:

```text
ReconciliationModelTests
```

Coverage:

- provider amount cannot be negative.

### Audit Tests

File:

```text
apps/audit/tests.py
```

Test classes:

```text
AuditLogModelTests
AuditServiceTests
AuditLogMiddlewareTests
AuditLogListApiTests
```

Coverage:

- audit log creation;
- target metadata derivation;
- request metadata capture;
- write-request middleware logging;
- read requests are not logged;
- support users can view audit logs;
- customers cannot view audit logs.

### Notifications Tests

File:

```text
apps/notifications/tests.py
```

Test class:

```text
NotificationEmailServiceTests
```

Coverage:

- generic email sending;
- order confirmation email;
- payment failed email;
- reservation expired email.

### Running Tests

Run the full suite:

```bash
python manage.py test
```

Run Django system checks and tests:

```bash
python manage.py check && python manage.py test
```

Run one app:

```bash
python manage.py test apps.payments
```

Run one test class:

```bash
python manage.py test apps.payments.tests.PaymobWebhookTests
```

Run tests inside Docker:

```bash
docker compose exec api python manage.py test
```

### Testing Philosophy

The project tests behavior rather than implementation details wherever possible.

Important testing goals:

- protect money and inventory rules;
- prevent duplicate payments and duplicate orders;
- verify idempotency;
- verify role-based access;
- verify external-provider boundaries with mocked or simulated clients;
- verify reports and exports;
- verify audit and notification side effects.

The test suite is intentionally heavy around payments and reservations because those are the highest-risk parts of an event ticketing backend.

