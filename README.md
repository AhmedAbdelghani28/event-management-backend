# Event Management Backend

A Django REST Framework backend for managing event ticket reservations, payments, orders, organizer sales reports, audit logs, and email notifications.

This project is built as a production-style backend. The core domain logic is intentionally kept in service layers so that HTTP views stay thin and payment/order workflows remain safe, testable, and transaction-aware.

## Table of Contents

- [Project Status](#project-status)
- [Tech Stack](#tech-stack)
- [Main Features](#main-features)
- [Architecture Overview](#architecture-overview)
- [Application Modules](#application-modules)
- [Environment Variables](#environment-variables)
- [Local Setup](#local-setup)
- [Docker Setup](#docker-setup)
- [Authentication and Roles](#authentication-and-roles)
- [Core Workflows](#core-workflows)
- [API Reference](#api-reference)
- [Paymob Integration](#paymob-integration)
- [Organizer Reporting](#organizer-reporting)
- [Audit Logging](#audit-logging)
- [Email Notifications](#email-notifications)
- [Background Jobs](#background-jobs)
- [Testing](#testing)
- [Useful Commands](#useful-commands)
- [Current Notes](#current-notes)

## Project Status

Implemented and tested:

- Custom user model with roles.
- JWT authentication.
- Role-based permissions.
- Event and ticket type domain logic.
- Reservation holds, cancellation, expiration, and safe inventory release.
- Celery task for expiring reservations.
- Payment attempt lifecycle.
- Real Paymob payment-intention client.
- Paymob webhook processing with HMAC verification.
- Paymob simulation mode for sandbox/demo use.
- Order and ticket creation after successful payment.
- Reconciliation record creation.
- Organizer sales summary and detailed reporting.
- Organizer CSV and PDF exports.
- Audit logging for API writes and important domain events.
- Email notifications for confirmed orders, failed payments, and expired reservations.
- Docker Compose setup for API, PostgreSQL, RabbitMQ, Celery worker, and Celery Beat.

Latest known full test suite checkpoint:

```bash
python manage.py check && python manage.py test
```

Result at the latest checkpoint:

```text
System check identified no issues.
176 tests passed.
```

## Tech Stack

- Python 3.12
- Django 5.2
- Django REST Framework
- Simple JWT
- PostgreSQL
- RabbitMQ
- Celery
- Celery Beat
- Docker Compose
- Paymob Unified Checkout / Intention API
- ReportLab for PDF export
- Django email framework

Main Python dependencies are listed in [`requirements/base.txt`](requirements/base.txt).

## Main Features

### Accounts

- Custom `User` model.
- Roles:
  - `CUSTOMER`
  - `ORGANIZER`
  - `SUPPORT`
- JWT login and refresh.
- Authenticated `/me` endpoint.
- Role permission classes.

### Events and Tickets

- Event lifecycle:
  - `DRAFT`
  - `PUBLISHED`
- Organizer ownership rules.
- Ticket type inventory:
  - total quantity
  - held quantity
  - sold quantity
  - available quantity
- Ticket type constraints prevent invalid inventory states.

### Reservations

- Reservation statuses:
  - `ACTIVE`
  - `CANCELLED`
  - `EXPIRED`
  - `CONFIRMED`
- Inventory is held when a reservation is created.
- Inventory is safely released when reservations are cancelled or expired.
- Expiration uses row locks and ticket-type grouping to avoid race conditions.
- Celery Beat can periodically expire due reservations.

### Payments

- `PaymentAttempt` model.
- Payment statuses:
  - `PENDING`
  - `SUCCESSFUL`
  - `FAILED`
- Idempotency key support.
- Merchant reference support.
- Paymob intention ID.
- Paymob transaction ID.
- One pending payment attempt per reservation.
- Failed payment handling.
- Successful payment finalization.
- Duplicate successful Paymob callbacks are idempotent.
- Late success after expiration/cancellation is handled through compensation state.

### Orders

- Successful payment creates:
  - `Order`
  - `Ticket` rows
  - `Reconciliation` row
- Fixed platform fee calculation.
- Organizer net amount calculation.
- Unique ticket codes.

### Organizer Reporting

- Organizer sales summary.
- Organizer detailed order report.
- Filter by date range.
- Filter by event ID.
- Export details as CSV.
- Export details as PDF.

### Audit Logging

- API write request logging.
- Important domain-event logging.
- Support-only audit log API.
- Logs actor, action, target, metadata, request path, method, IP address, and user agent.

### Notifications

- Email notification service.
- Order confirmation email.
- Payment failed email.
- Reservation expired email.
- Notification sent/skipped events are audited.

## Architecture Overview

The project follows a service-first architecture:

```text
HTTP request
    -> DRF view
        -> service layer
            -> database transaction / row locks when needed
            -> external provider client only outside DB transactions
                -> response
```

Important architecture rule:

```text
Do not make Paymob HTTP requests while a database transaction is open.
```

The payment flow follows this shape:

```text
Customer starts payment
    -> create local PaymentAttempt inside a DB transaction
    -> transaction closes
    -> create Paymob Payment Intention through provider client
    -> return checkout data to customer
    -> Paymob sends webhook
    -> verify HMAC
    -> finalize successful payment
    -> create order, tickets, reconciliation
```

For sandbox/demo mode, the same local backend flow is used, but the Paymob HTTP call is replaced by a simulated provider.

## Application Modules

```text
apps/
  accounts/
    Custom user model, role permissions, auth-related tests, /me endpoint.

  events/
    Event and TicketType models plus event/ticket service-layer rules.

  reservations/
    Reservation model, reservation service logic, expiration task.

  payments/
    PaymentAttempt model, Paymob provider client, payment services, payment APIs.

  orders/
    Order and Ticket models, order services, organizer reports, CSV/PDF exports.

  reconciliation/
    Reconciliation model used when orders are created.

  audit/
    AuditLog model, audit service, middleware, support audit API.

  notifications/
    Email notification service and notification tests.
```

## Environment Variables

Create a `.env` file in the project root. Use `.env.example` as the template.

Required local development variables:

```env
DJANGO_SECRET_KEY=replace-with-a-secure-secret-key
DJANGO_DEBUG=True
DJANGO_ALLOWED_HOSTS=localhost,127.0.0.1

POSTGRES_DB=event_management
POSTGRES_USER=event_user
POSTGRES_PASSWORD=replace-with-a-secure-password
POSTGRES_HOST=localhost
POSTGRES_PORT=5433

RABBITMQ_USER=event_user
RABBITMQ_PASSWORD=replace-with-a-secure-password
RABBITMQ_HOST=localhost
RABBITMQ_PORT=5672
RABBITMQ_MANAGEMENT_PORT=15672
```

Paymob variables:

```env
PAYMOB_SECRET_KEY=
PAYMOB_PUBLIC_KEY=
PAYMOB_INTEGRATION_ID=
PAYMOB_HMAC_SECRET=
PAYMOB_SIMULATION_MODE=False
```

Optional Paymob variables:

```env
PAYMOB_BASE_URL=https://accept.paymob.com
PAYMOB_CURRENCY=EGP
PAYMOB_BILLING_COUNTRY=EG
PAYMOB_DEFAULT_BILLING_PHONE_NUMBER=NA
```

Email variables:

```env
EMAIL_BACKEND=django.core.mail.backends.console.EmailBackend
EMAIL_HOST=
EMAIL_PORT=587
EMAIL_HOST_USER=
EMAIL_HOST_PASSWORD=
EMAIL_USE_TLS=True
DEFAULT_FROM_EMAIL=Event Management <no-reply@example.com>
```

For local development, `console.EmailBackend` prints emails to the terminal instead of sending real email.

Security note:

- `.env` must stay private.
- Do not commit real Paymob keys, database passwords, RabbitMQ passwords, or Django secret keys.
- `.env.example` should contain placeholders only.

## Local Setup

From the project root:

```bash
python -m venv .venv
source .venv/bin/activate
pip install -r requirements/base.txt
```

Create your `.env`:

```bash
cp .env.example .env
```

Run migrations:

```bash
python manage.py migrate
```

Run the development server:

```bash
python manage.py runserver
```

The API will be available at:

```text
http://localhost:8000/
```

Run tests:

```bash
python manage.py test
```

## Docker Setup

Build and start all services:

```bash
docker compose up --build
```

Run migrations inside Docker:

```bash
docker compose exec api python manage.py migrate
```

Run tests inside Docker:

```bash
docker compose exec api python manage.py test
```

Services:

| Service | Purpose |
| --- | --- |
| `api` | Django development server |
| `worker` | Celery worker |
| `beat` | Celery Beat scheduler |
| `db` | PostgreSQL |
| `rabbitmq` | RabbitMQ broker and management UI |

Default local URLs:

| Tool | URL |
| --- | --- |
| API | `http://localhost:8000/` |
| RabbitMQ Management | `http://localhost:15672/` |

## Authentication and Roles

The project uses JWT authentication through Simple JWT.

Roles:

| Role | Purpose |
| --- | --- |
| `CUSTOMER` | Makes reservations and payments |
| `ORGANIZER` | Owns events and views sales reports |
| `SUPPORT` | Reviews audit logs and operational activity |

Use the `Authorization` header for protected APIs:

```http
Authorization: Bearer <access_token>
```

## Core Workflows

### Customer Payment Flow

```text
1. Customer has an active reservation.
2. Customer starts payment with an idempotency key.
3. Backend creates a local pending PaymentAttempt.
4. Backend creates a Paymob intention or simulated intention.
5. Customer pays through checkout.
6. Paymob sends webhook, or simulation endpoint is called.
7. Backend finalizes the payment.
8. Reservation becomes CONFIRMED.
9. Held inventory becomes sold inventory.
10. Order, tickets, and reconciliation row are created.
11. Customer receives an order confirmation email.
```

### Failed Payment Flow

```text
1. Paymob sends a failed transaction webhook.
2. Backend verifies the callback.
3. PaymentAttempt becomes FAILED.
4. Customer receives a payment failed email.
5. Reservation remains available according to its existing expiration rules.
```

### Expired Reservation Flow

```text
1. Celery Beat runs the expiration task.
2. Due active reservations are grouped by ticket type.
3. Ticket type row is locked.
4. Expired reservations become EXPIRED.
5. Held inventory is released.
6. Customer receives a reservation expired email.
```

### Late Successful Payment Flow

If a successful Paymob callback arrives after the reservation is expired or cancelled:

```text
1. PaymentAttempt becomes SUCCESSFUL.
2. Compensation status becomes REQUIRED.
3. No order is created.
4. No tickets are created.
5. Inventory is not sold.
```

This protects inventory correctness while keeping a record that money may need manual compensation/refund handling.

## API Reference

Only the routes currently wired in `config/urls.py` are listed here.

### Login

```http
POST /api/auth/login/
Content-Type: application/json

{
  "username": "customer1",
  "password": "password"
}
```

Response:

```json
{
  "refresh": "<refresh_token>",
  "access": "<access_token>"
}
```

### Refresh Token

```http
POST /api/auth/refresh/
Content-Type: application/json

{
  "refresh": "<refresh_token>"
}
```

Response:

```json
{
  "access": "<new_access_token>"
}
```

### Current User

```http
GET /api/auth/me/
Authorization: Bearer <access_token>
```

Response:

```json
{
  "id": 1,
  "username": "customer1",
  "email": "customer@example.com",
  "role": "CUSTOMER"
}
```

### Start Payment

Role: `CUSTOMER`

```http
POST /api/payments/start/
Authorization: Bearer <access_token>
Idempotency-Key: unique-payment-key-1
Content-Type: application/json

{
  "reservation_id": 1
}
```

Response:

```json
{
  "payment_attempt_id": 1,
  "merchant_reference": "pay_...",
  "paymob_intention_id": "paymob-or-simulated-id",
  "client_secret": "client-secret",
  "checkout_url": "https://accept.paymob.com/unifiedcheckout/?..."
}
```

Notes:

- `Idempotency-Key` is required.
- Repeating the same request with the same key returns the same compatible payment attempt.
- Reusing the same key for a different reservation or amount is rejected.

### Simulate Successful Payment

Role: `CUSTOMER`

This endpoint is for local/sandbox demo mode only.

```http
POST /api/payments/simulate-success/
Authorization: Bearer <access_token>
Content-Type: application/json

{
  "payment_attempt_id": 1
}
```

Response:

```json
{
  "payment_attempt_id": 1,
  "payment_status": "SUCCESSFUL",
  "compensation_status": "NONE",
  "order_id": 1
}
```

### Payment Status

Role: owner customer of the payment attempt

```http
GET /api/payments/status/1/
Authorization: Bearer <access_token>
```

Response after a normal successful payment:

```json
{
  "payment_attempt_id": 1,
  "payment_status": "SUCCESSFUL",
  "compensation_status": "NONE",
  "merchant_reference": "pay_...",
  "paymob_intention_id": "simulated-pay_...",
  "order": {
    "id": 1,
    "status": "CONFIRMED",
    "gross_amount_cents": 1000,
    "platform_fee_cents": 500,
    "organizer_net_cents": 500,
    "ticket_count": 1,
    "tickets": [
      {
        "id": 1,
        "code": "ticket_...",
        "status": "ACTIVE"
      }
    ]
  }
}
```

Response when payment succeeded but compensation is required:

```json
{
  "payment_attempt_id": 1,
  "payment_status": "SUCCESSFUL",
  "compensation_status": "REQUIRED",
  "merchant_reference": "pay_...",
  "paymob_intention_id": "simulated-pay_...",
  "order": null
}
```

### Paymob Webhook

Public endpoint used by Paymob:

```http
POST /api/payments/paymob/webhook/
Content-Type: application/json
```

The webhook handler:

- verifies HMAC before trusting the callback;
- finds the payment attempt by merchant reference;
- validates amount;
- validates integration ID;
- marks failed transactions as failed;
- finalizes successful transactions;
- ignores non-final pending callbacks;
- handles duplicate successful callbacks idempotently.

### Organizer Order Summary

Role: `ORGANIZER`

```http
GET /api/orders/organizer/summary/
Authorization: Bearer <access_token>
```

Optional filters:

```text
created_at_from=<ISO 8601 datetime>
created_at_to=<ISO 8601 datetime>
event_id=<event id>
```

Example:

```http
GET /api/orders/organizer/summary/?event_id=1
Authorization: Bearer <access_token>
```

Response:

```json
{
  "order_count": 3,
  "ticket_count": 5,
  "gross_amount_cents": 7500,
  "platform_fee_cents": 1500,
  "organizer_net_cents": 6000
}
```

### Organizer Order Details

Role: `ORGANIZER`

```http
GET /api/orders/organizer/details/
Authorization: Bearer <access_token>
```

Optional filters:

```text
created_at_from=<ISO 8601 datetime>
created_at_to=<ISO 8601 datetime>
event_id=<event id>
```

Response:

```json
{
  "results": [
    {
      "order_id": 1,
      "order_status": "CONFIRMED",
      "created_at": "2026-08-16T12:00:00Z",
      "event_id": 1,
      "event_title": "Backend Summit",
      "ticket_type_id": 1,
      "ticket_type_name": "General Admission",
      "customer_id": 2,
      "customer_username": "customer1",
      "quantity": 2,
      "ticket_count": 2,
      "gross_amount_cents": 5000,
      "platform_fee_cents": 500,
      "organizer_net_cents": 4500,
      "payment_attempt_id": 1,
      "payment_status": "SUCCESSFUL",
      "merchant_reference": "pay_..."
    }
  ]
}
```

### Organizer Order Details CSV

Role: `ORGANIZER`

```http
GET /api/orders/organizer/details.csv
Authorization: Bearer <access_token>
```

Supports the same filters as the JSON details endpoint.

Response content type:

```text
text/csv
```

### Organizer Order Details PDF

Role: `ORGANIZER`

```http
GET /api/orders/organizer/details.pdf
Authorization: Bearer <access_token>
```

Supports the same filters as the JSON details endpoint.

Response content type:

```text
application/pdf
```

### Audit Log List

Role: `SUPPORT`

```http
GET /api/audit/logs/
Authorization: Bearer <access_token>
```

Response:

```json
{
  "results": [
    {
      "id": 1,
      "actor_id": 3,
      "actor_username": "support1",
      "action": "api.request.post",
      "target_type": "",
      "target_id": "",
      "metadata": {
        "status_code": 201
      },
      "request_method": "POST",
      "request_path": "/api/payments/start/",
      "ip_address": "127.0.0.1",
      "user_agent": "PostmanRuntime/...",
      "created_at": "2026-08-16T12:00:00Z"
    }
  ]
}
```

## Paymob Integration

### Real Paymob Mode

Use real Paymob mode when your Paymob dashboard account is ready and your integration ID works with the Intention API.

```env
PAYMOB_SIMULATION_MODE=False
PAYMOB_SECRET_KEY=<secret-key-from-paymob>
PAYMOB_PUBLIC_KEY=<public-key-from-paymob>
PAYMOB_INTEGRATION_ID=<integration-id-from-paymob>
PAYMOB_HMAC_SECRET=<hmac-secret-from-paymob>
```

Real mode calls Paymob's Intention API to create a checkout session and returns a Unified Checkout URL.

### Simulation Mode

Use simulation mode for local development, demos, and when the Paymob sandbox dashboard is not fully activated.

```env
PAYMOB_SIMULATION_MODE=True
```

Simulation mode:

- creates a real local `PaymentAttempt`;
- does not call Paymob over HTTP;
- generates a simulated Paymob intention ID;
- generates a simulated client secret;
- returns a local simulated checkout URL;
- lets you call `/api/payments/simulate-success/`;
- runs the real successful-payment finalization logic.

This means orders, tickets, reconciliation, audit logs, and emails are still exercised.

### Paymob Webhook Rules

The backend treats the Paymob transaction callback as authoritative only after validation:

- HMAC must be valid.
- Merchant reference must map to a local `PaymentAttempt`.
- Amount must match the local payment attempt.
- Integration ID must match settings.
- Duplicate successful callbacks must not create duplicate orders.
- Failed callbacks mark pending attempts as failed.

## Organizer Reporting

Organizer reporting is scoped by event ownership:

```text
Order -> Reservation -> TicketType -> Event -> Organizer
```

An organizer only sees orders for events they own.

Available report outputs:

- JSON summary.
- JSON details.
- CSV details.
- PDF details.

Available filters:

- `created_at_from`
- `created_at_to`
- `event_id`

Money fields are stored as integer cents.

Platform fee:

```text
platform_fee_cents = min(settings.PLATFORM_FEE_CENTS, gross_amount_cents)
organizer_net_cents = gross_amount_cents - platform_fee_cents
```

Current default platform fee:

```text
500 cents
```

## Audit Logging

Audit logs are stored in the `AuditLog` model.

The audit system records:

- actor user;
- action name;
- target model type;
- target object ID;
- metadata;
- request method;
- request path;
- IP address;
- user agent;
- timestamp.

Examples of domain audit actions:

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

The middleware also records API write requests:

```text
POST
PUT
PATCH
DELETE
```

Paymob webhook requests are excluded from generic middleware logging because they have dedicated webhook audit entries.

## Email Notifications

The notification service uses Django's email framework.

Implemented notifications:

| Event | Recipient | Behavior |
| --- | --- | --- |
| Order confirmed | Customer | Sent after order and tickets are created |
| Payment failed | Customer | Sent when a pending payment attempt becomes failed |
| Reservation expired | Customer | Sent when expiration task/service expires a reservation |

If the customer has no email address:

- email sending is skipped;
- a skipped notification audit log is recorded.

For local development:

```env
EMAIL_BACKEND=django.core.mail.backends.console.EmailBackend
```

This prints email content to the server terminal.

## Background Jobs

Celery is configured with RabbitMQ.

The reservation expiration task:

```text
apps.reservations.tasks.expire_due_reservations
```

The task:

1. Finds active reservations whose `expires_at` is in the past.
2. Groups work by `ticket_type_id`.
3. Locks each ticket type during expiration.
4. Marks due reservations as `EXPIRED`.
5. Releases held inventory.
6. Sends expiration emails.
7. Records audit logs.

Celery Beat runs the periodic schedule defined in `config/settings/base.py`.

## Testing

Run the full test suite:

```bash
python manage.py test
```

Run selected app tests:

```bash
python manage.py test apps.accounts
python manage.py test apps.events
python manage.py test apps.reservations
python manage.py test apps.payments
python manage.py test apps.orders
python manage.py test apps.audit
python manage.py test apps.notifications
```

Run Django checks:

```bash
python manage.py check
```

Run checks and tests together:

```bash
python manage.py check && python manage.py test
```

The test suite covers:

- user roles and authentication;
- event lifecycle rules;
- ticket inventory constraints;
- reservation creation, cancellation, and expiration;
- Celery expiration behavior;
- payment idempotency;
- Paymob client behavior;
- Paymob webhook HMAC and transaction processing;
- failed payment handling;
- late successful payment compensation behavior;
- successful payment order/ticket/reconciliation creation;
- payment simulation mode;
- payment status API;
- organizer reporting APIs;
- CSV and PDF report exports;
- audit log service, middleware, and API;
- email notification behavior.

## Useful Commands

Install dependencies:

```bash
pip install -r requirements/base.txt
```

Create migrations:

```bash
python manage.py makemigrations
```

Apply migrations:

```bash
python manage.py migrate
```

Create a superuser:

```bash
python manage.py createsuperuser
```

Start local server:

```bash
python manage.py runserver
```

Start Docker services:

```bash
docker compose up --build
```

Run API tests in Docker:

```bash
docker compose exec api python manage.py test
```

Run Celery worker manually:

```bash
celery -A config worker -l info
```

Run Celery Beat manually:

```bash
celery -A config beat -l info
```

## Current Notes

- Event and reservation domain logic exists in service layers and tests.
- The currently wired public HTTP routes are the routes listed in `config/urls.py`.
- Paymob real mode depends on a Paymob dashboard integration ID that works with the Intention API.
- When the Paymob sandbox/dashboard is not fully ready, use `PAYMOB_SIMULATION_MODE=True`.
- Before production deployment, replace local development settings with secure production settings.
- Before production deployment, configure a real HTTPS webhook URL for Paymob callbacks.
- Before production deployment, configure a real email backend.

