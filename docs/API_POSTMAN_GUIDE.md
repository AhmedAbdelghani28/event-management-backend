# API And Postman Testing Guide

## Purpose

This document explains how to test the Event Management Backend HTTP APIs with Postman.

It covers:

- base URL setup;
- Postman environment variables;
- authentication;
- required headers;
- endpoint index;
- recommended testing order.

Later sections will expand each endpoint with full request and response examples.

## Base URL

Local Django server:

```text
http://localhost:8000
```

Postman environment variable:

```text
base_url = http://localhost:8000
```

Use endpoints like:

```text
{{base_url}}/api/auth/login/
```

## Recommended Postman Environment Variables

Create a Postman environment named:

```text
Event Management Local
```

Add these variables:

| Variable | Example |
| --- | --- |
| `base_url` | `http://localhost:8000` |
| `access_token` | empty at first |
| `refresh_token` | empty at first |
| `customer_username` | `customer1` |
| `customer_password` | `TestPass123!` |
| `organizer_username` | `organizer1` |
| `organizer_password` | `TestPass123!` |
| `support_username` | `support1` |
| `support_password` | `TestPass123!` |
| `reservation_id` | set after creating test data |
| `payment_attempt_id` | set after starting payment |
| `idempotency_key` | `manual-test-payment-1` |

## Authentication Header

Protected endpoints require:

```http
Authorization: Bearer {{access_token}}
```

In Postman:

1. Open the request.
2. Go to the `Authorization` tab.
3. Select `Bearer Token`.
4. Put:

```text
{{access_token}}
```

## JSON Header

For JSON requests, use:

```http
Content-Type: application/json
```

Postman usually adds this automatically when the body type is `raw` and format is `JSON`.

## Idempotency Header

Starting a payment requires:

```http
Idempotency-Key: {{idempotency_key}}
```

Use a new idempotency key for each new payment request.

Reusing the same idempotency key with the same reservation and same amount should return the same payment attempt.

Reusing the same idempotency key for a different reservation or amount should fail.

## Roles

The project has three roles:

| Role | Main API Access |
| --- | --- |
| `CUSTOMER` | payment start, payment simulation, payment status |
| `ORGANIZER` | order summary, order details, CSV export, PDF export |
| `SUPPORT` | audit logs |

Use the correct user role before calling role-protected endpoints.

## Endpoint Index

### Authentication

| Method | Endpoint | Auth | Purpose |
| --- | --- | --- | --- |
| `POST` | `/api/auth/login/` | Public | Get access and refresh tokens |
| `POST` | `/api/auth/refresh/` | Public | Get a new access token |
| `GET` | `/api/auth/me/` | Authenticated | Get current user profile |

### Payments

| Method | Endpoint | Auth | Role | Purpose |
| --- | --- | --- | --- | --- |
| `POST` | `/api/payments/start/` | Required | `CUSTOMER` | Start Paymob or simulated checkout |
| `POST` | `/api/payments/simulate-success/` | Required | `CUSTOMER` | Simulate successful payment in simulation mode |
| `GET` | `/api/payments/status/<payment_attempt_id>/` | Required | `CUSTOMER` | Check payment/order/ticket result |
| `POST` | `/api/payments/paymob/webhook/` | Public with HMAC | Paymob | Provider callback endpoint |

### Organizer Reports

| Method | Endpoint | Auth | Role | Purpose |
| --- | --- | --- | --- | --- |
| `GET` | `/api/orders/organizer/summary/` | Required | `ORGANIZER` | Organizer sales summary |
| `GET` | `/api/orders/organizer/details/` | Required | `ORGANIZER` | Organizer detailed order rows |
| `GET` | `/api/orders/organizer/details.csv` | Required | `ORGANIZER` | CSV export |
| `GET` | `/api/orders/organizer/details.pdf` | Required | `ORGANIZER` | PDF export |

Supported organizer report query parameters:

```text
created_at_from
created_at_to
event_id
```

### Audit

| Method | Endpoint | Auth | Role | Purpose |
| --- | --- | --- | --- | --- |
| `GET` | `/api/audit/logs/` | Required | `SUPPORT` | Latest 100 audit logs |

## Recommended Testing Order

Use this order when testing manually in Postman:

1. Login as a customer.
2. Call `/api/auth/me/`.
3. Start a payment for an active reservation.
4. Simulate successful payment.
5. Check payment status.
6. Login as an organizer.
7. Check organizer summary.
8. Check organizer details.
9. Export CSV.
10. Export PDF.
11. Login as support.
12. Check audit logs.

## Important Current Project Note

Event and reservation HTTP endpoints are not currently wired in `config/urls.py`.

For manual API testing, create seed data through:

- Django shell;
- Django admin;
- test fixtures;
- service-layer helper scripts.

Once a valid active reservation exists, the payment and reporting APIs can be tested through Postman.

## Authentication Endpoints

### Login

Endpoint:

```http
POST {{base_url}}/api/auth/login/
```

Auth:

```text
No auth required
```

Headers:

```http
Content-Type: application/json
```

Body:

```json
{
  "username": "{{customer_username}}",
  "password": "{{customer_password}}"
}
```

Successful response:

```http
200 OK
```

Example response:

```json
{
  "refresh": "refresh-token-value",
  "access": "access-token-value"
}
```

Postman Tests script:

```javascript
const data = pm.response.json();

pm.environment.set("access_token", data.access);
pm.environment.set("refresh_token", data.refresh);

pm.test("login succeeded", function () {
  pm.response.to.have.status(200);
});

pm.test("tokens exist", function () {
  pm.expect(data.access).to.be.a("string");
  pm.expect(data.refresh).to.be.a("string");
});
```

Use this same endpoint to log in as different roles by changing the body:

Customer:

```json
{
  "username": "{{customer_username}}",
  "password": "{{customer_password}}"
}
```

Organizer:

```json
{
  "username": "{{organizer_username}}",
  "password": "{{organizer_password}}"
}
```

Support:

```json
{
  "username": "{{support_username}}",
  "password": "{{support_password}}"
}
```

When you log in as a different role, the `access_token` environment variable should be replaced with that role's token.

### Refresh Token

Endpoint:

```http
POST {{base_url}}/api/auth/refresh/
```

Auth:

```text
No auth header required
```

Headers:

```http
Content-Type: application/json
```

Body:

```json
{
  "refresh": "{{refresh_token}}"
}
```

Successful response:

```http
200 OK
```

Example response:

```json
{
  "access": "new-access-token-value"
}
```

Postman Tests script:

```javascript
const data = pm.response.json();

pm.environment.set("access_token", data.access);

pm.test("refresh succeeded", function () {
  pm.response.to.have.status(200);
});

pm.test("new access token exists", function () {
  pm.expect(data.access).to.be.a("string");
});
```

### Current User

Endpoint:

```http
GET {{base_url}}/api/auth/me/
```

Auth:

```http
Authorization: Bearer {{access_token}}
```

Body:

```text
No body
```

Successful response:

```http
200 OK
```

Example response:

```json
{
  "id": 1,
  "username": "customer1",
  "email": "customer@example.com",
  "first_name": "Test",
  "last_name": "Customer",
  "role": "CUSTOMER"
}
```

Postman Tests script:

```javascript
const data = pm.response.json();

pm.test("me succeeded", function () {
  pm.response.to.have.status(200);
});

pm.test("user has role", function () {
  pm.expect(data.role).to.be.oneOf(["CUSTOMER", "ORGANIZER", "SUPPORT"]);
});
```

Common failure:

```http
401 Unauthorized
```

Usually means:

- `access_token` is missing;
- token is expired;
- token was not copied into the Authorization header;
- you are using the wrong Postman environment.

## Seed Data For Manual API Testing

The current project does not expose public HTTP endpoints for creating events or reservations.

Before testing payment APIs in Postman, create test data through Django shell.

This command creates:

- customer user;
- organizer user;
- support user;
- published event;
- ticket type;
- active reservation;
- held inventory.

Run:

```bash
python manage.py shell -c "exec(\"\"\"
from datetime import timedelta
from django.contrib.auth import get_user_model
from django.utils import timezone
from apps.events.models import Event, TicketType
from apps.reservations.models import Reservation

User = get_user_model()
now = timezone.now()

customer, _ = User.objects.update_or_create(
    username='customer1',
    defaults={
        'email': 'customer@example.com',
        'first_name': 'Test',
        'last_name': 'Customer',
        'role': User.Role.CUSTOMER,
    },
)
customer.set_password('TestPass123!')
customer.save()

organizer, _ = User.objects.update_or_create(
    username='organizer1',
    defaults={
        'email': 'organizer@example.com',
        'first_name': 'Test',
        'last_name': 'Organizer',
        'role': User.Role.ORGANIZER,
    },
)
organizer.set_password('TestPass123!')
organizer.save()

support, _ = User.objects.update_or_create(
    username='support1',
    defaults={
        'email': 'support@example.com',
        'first_name': 'Test',
        'last_name': 'Support',
        'role': User.Role.SUPPORT,
    },
)
support.set_password('TestPass123!')
support.save()

event = Event.objects.create(
    organizer=organizer,
    title='Postman Test Event',
    description='Created for manual API testing.',
    status=Event.Status.PUBLISHED,
    starts_at=now + timedelta(days=1),
    ends_at=now + timedelta(days=1, hours=2),
)

ticket_type = TicketType.objects.create(
    event=event,
    name='General Admission',
    price_cents=1000,
    total_quantity=20,
    held_quantity=1,
    hold_duration_minutes=10,
)

reservation = Reservation.objects.create(
    customer=customer,
    ticket_type=ticket_type,
    quantity=1,
    status=Reservation.Status.ACTIVE,
    expires_at=now + timedelta(minutes=10),
)

print('customer_username:', customer.username)
print('customer_password: TestPass123!')
print('organizer_username:', organizer.username)
print('organizer_password: TestPass123!')
print('support_username:', support.username)
print('support_password: TestPass123!')
print('event_id:', event.id)
print('ticket_type_id:', ticket_type.id)
print('reservation_id:', reservation.id)
\"\"\")"
```

Copy the printed `reservation_id` into the Postman environment:

```text
reservation_id = <printed reservation_id>
```

Also confirm these Postman environment variables:

```text
customer_username = customer1
customer_password = TestPass123!
organizer_username = organizer1
organizer_password = TestPass123!
support_username = support1
support_password = TestPass123!
```

Important:

```text
Reservation holds expire.
```

If payment start says the reservation is expired, run the seed command again and use the new `reservation_id`.

## Payment Endpoints

These endpoints should be tested while logged in as a `CUSTOMER`.

Before starting:

1. Run the seed-data command.
2. Copy `reservation_id` into Postman.
3. Login as `customer1`.
4. Confirm `access_token` is set.
5. Set a fresh `idempotency_key`.

For local testing without real Paymob dashboard activation, use:

```env
PAYMOB_SIMULATION_MODE=True
```

### Start Payment

Endpoint:

```http
POST {{base_url}}/api/payments/start/
```

Auth:

```http
Authorization: Bearer {{access_token}}
```

Required headers:

```http
Content-Type: application/json
Idempotency-Key: {{idempotency_key}}
```

Body:

```json
{
  "reservation_id": "{{reservation_id}}"
}
```

Successful response:

```http
201 Created
```

Example response in simulation mode:

```json
{
  "payment_attempt_id": 1,
  "merchant_reference": "pay_abc123",
  "paymob_intention_id": "simulated-pay_abc123",
  "client_secret": "simulated_client_secret_pay_abc123",
  "checkout_url": "http://localhost:8000/payments/simulated-checkout/?clientSecret=simulated_client_secret_pay_abc123&simulated=true"
}
```

Postman Tests script:

```javascript
const data = pm.response.json();

pm.environment.set("payment_attempt_id", data.payment_attempt_id);
pm.environment.set("merchant_reference", data.merchant_reference);
pm.environment.set("client_secret", data.client_secret);

pm.test("payment start succeeded", function () {
  pm.response.to.have.status(201);
});

pm.test("payment attempt id exists", function () {
  pm.expect(data.payment_attempt_id).to.be.a("number");
});

pm.test("checkout data exists", function () {
  pm.expect(data.client_secret).to.be.a("string");
  pm.expect(data.checkout_url).to.be.a("string");
});
```

Common failures:

| Status | Meaning |
| --- | --- |
| `400` | Missing reservation ID, invalid idempotency key, expired/cancelled reservation, or pending payment already exists |
| `401` | Missing or expired token |
| `403` | Logged-in user is not a customer |
| `404` | Reservation not found |
| `502` | Paymob checkout could not be started in real provider mode |

### Simulate Successful Payment

Endpoint:

```http
POST {{base_url}}/api/payments/simulate-success/
```

Auth:

```http
Authorization: Bearer {{access_token}}
```

Headers:

```http
Content-Type: application/json
```

Body:

```json
{
  "payment_attempt_id": "{{payment_attempt_id}}"
}
```

Successful response:

```http
200 OK
```

Example response:

```json
{
  "payment_attempt_id": 1,
  "payment_status": "SUCCESSFUL",
  "compensation_status": "NONE",
  "order_id": 1
}
```

Postman Tests script:

```javascript
const data = pm.response.json();

pm.environment.set("order_id", data.order_id);

pm.test("simulation succeeded", function () {
  pm.response.to.have.status(200);
});

pm.test("payment is successful", function () {
  pm.expect(data.payment_status).to.eql("SUCCESSFUL");
});
```

Common failures:

| Status | Meaning |
| --- | --- |
| `400` | Simulation mode disabled, checkout not created yet, or payment cannot be finalized |
| `401` | Missing or expired token |
| `403` | Trying to simulate another customer's payment |
| `404` | Payment attempt not found |

### Check Payment Status

Endpoint:

```http
GET {{base_url}}/api/payments/status/{{payment_attempt_id}}/
```

Auth:

```http
Authorization: Bearer {{access_token}}
```

Body:

```text
No body
```

Successful response:

```http
200 OK
```

Example response after successful payment:

```json
{
  "payment_attempt_id": 1,
  "payment_status": "SUCCESSFUL",
  "compensation_status": "NONE",
  "merchant_reference": "pay_abc123",
  "paymob_intention_id": "simulated-pay_abc123",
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
        "code": "ticket_abc123",
        "status": "ACTIVE"
      }
    ]
  }
}
```

Postman Tests script:

```javascript
const data = pm.response.json();

pm.test("payment status loaded", function () {
  pm.response.to.have.status(200);
});

pm.test("payment attempt id matches environment", function () {
  pm.expect(String(data.payment_attempt_id)).to.eql(String(pm.environment.get("payment_attempt_id")));
});

pm.test("order exists after success", function () {
  pm.expect(data.order).to.be.an("object");
});
```

Common failures:

| Status | Meaning |
| --- | --- |
| `401` | Missing or expired token |
| `403` | Trying to view another customer's payment |
| `404` | Payment attempt not found |

### Paymob Webhook

Endpoint:

```http
POST {{base_url}}/api/payments/paymob/webhook/
```

Real Paymob callbacks must include a valid HMAC query parameter:

```text
?hmac=<paymob_hmac>
```

Auth:

```text
No bearer token. Paymob authenticates through HMAC.
```

Important:

```text
Do not trust webhook data unless HMAC verification succeeds.
```

Successful accepted response:

```http
202 Accepted
```

Example response:

```json
{
  "detail": "Paymob webhook processed.",
  "processed": true
}
```

Common failures:

| Status | Meaning |
| --- | --- |
| `400` | Invalid HMAC, amount mismatch, wrong integration ID, or invalid payload |
| `404` | Payment attempt not found for merchant reference |

For normal local manual testing, use `/api/payments/simulate-success/` instead of manually calling the webhook.

## Organizer Report Endpoints

These endpoints should be tested while logged in as an `ORGANIZER`.

Before starting:

1. Run seed data.
2. Login as the customer.
3. Start and simulate a successful payment.
4. Login as `organizer1`.
5. Confirm `access_token` is now the organizer token.

Organizer report endpoints only show orders for events owned by the authenticated organizer.

### Organizer Sales Summary

Endpoint:

```http
GET {{base_url}}/api/orders/organizer/summary/
```

Auth:

```http
Authorization: Bearer {{access_token}}
```

Body:

```text
No body
```

Successful response:

```http
200 OK
```

Example response:

```json
{
  "order_count": 1,
  "ticket_count": 1,
  "gross_amount_cents": 1000,
  "platform_fee_cents": 500,
  "organizer_net_cents": 500
}
```

Postman Tests script:

```javascript
const data = pm.response.json();

pm.test("summary loaded", function () {
  pm.response.to.have.status(200);
});

pm.test("summary has money fields", function () {
  pm.expect(data).to.have.property("gross_amount_cents");
  pm.expect(data).to.have.property("platform_fee_cents");
  pm.expect(data).to.have.property("organizer_net_cents");
});
```

Optional filters:

```text
?created_at_from=2026-08-16T00:00:00Z
?created_at_to=2026-08-17T00:00:00Z
?event_id=1
```

Combined example:

```http
GET {{base_url}}/api/orders/organizer/summary/?event_id=1&created_at_from=2026-08-16T00:00:00Z
```

### Organizer Order Details

Endpoint:

```http
GET {{base_url}}/api/orders/organizer/details/
```

Auth:

```http
Authorization: Bearer {{access_token}}
```

Successful response:

```http
200 OK
```

Example response:

```json
{
  "results": [
    {
      "order_id": 1,
      "order_status": "CONFIRMED",
      "created_at": "2026-08-16T12:00:00Z",
      "event_id": 1,
      "event_title": "Postman Test Event",
      "ticket_type_id": 1,
      "ticket_type_name": "General Admission",
      "customer_id": 1,
      "customer_username": "customer1",
      "quantity": 1,
      "ticket_count": 1,
      "gross_amount_cents": 1000,
      "platform_fee_cents": 500,
      "organizer_net_cents": 500,
      "payment_attempt_id": 1,
      "payment_status": "SUCCESSFUL",
      "merchant_reference": "pay_abc123"
    }
  ]
}
```

Postman Tests script:

```javascript
const data = pm.response.json();

pm.test("details loaded", function () {
  pm.response.to.have.status(200);
});

pm.test("results array exists", function () {
  pm.expect(data.results).to.be.an("array");
});
```

Optional filters:

```text
created_at_from
created_at_to
event_id
```

### Organizer CSV Export

Endpoint:

```http
GET {{base_url}}/api/orders/organizer/details.csv
```

Auth:

```http
Authorization: Bearer {{access_token}}
```

Successful response:

```http
200 OK
```

Expected response headers:

```http
Content-Type: text/csv
Content-Disposition: attachment; filename="organizer-order-details.csv"
```

Postman Tests script:

```javascript
pm.test("csv export succeeded", function () {
  pm.response.to.have.status(200);
});

pm.test("csv contains header", function () {
  pm.expect(pm.response.text()).to.include("order_id");
  pm.expect(pm.response.text()).to.include("organizer_net_cents");
});
```

In Postman, use `Send and Download` if you want to save the CSV file.

### Organizer PDF Export

Endpoint:

```http
GET {{base_url}}/api/orders/organizer/details.pdf
```

Auth:

```http
Authorization: Bearer {{access_token}}
```

Successful response:

```http
200 OK
```

Expected response headers:

```http
Content-Type: application/pdf
Content-Disposition: attachment; filename="organizer-order-details.pdf"
```

Postman Tests script:

```javascript
pm.test("pdf export succeeded", function () {
  pm.response.to.have.status(200);
});

pm.test("pdf content type", function () {
  pm.expect(pm.response.headers.get("Content-Type")).to.include("application/pdf");
});
```

In Postman, use `Send and Download` to save the PDF file.

### Organizer Report Common Failures

| Status | Meaning |
| --- | --- |
| `400` | Invalid `created_at_from`, `created_at_to`, or `event_id` query parameter |
| `401` | Missing or expired token |
| `403` | Logged-in user is not an organizer |

## Audit Endpoint

This endpoint should be tested while logged in as a `SUPPORT` user.

Before starting:

1. Run a few API write requests, such as login, payment start, or payment simulation.
2. Login as `support1`.
3. Confirm `access_token` is now the support token.

### List Audit Logs

Endpoint:

```http
GET {{base_url}}/api/audit/logs/
```

Auth:

```http
Authorization: Bearer {{access_token}}
```

Body:

```text
No body
```

Successful response:

```http
200 OK
```

Example response:

```json
{
  "results": [
    {
      "id": 1,
      "actor_id": 1,
      "actor_username": "customer1",
      "action": "payment.attempt.started",
      "target_type": "payments.PaymentAttempt",
      "target_id": "1",
      "metadata": {
        "reservation_id": 1,
        "amount_cents": 1000,
        "merchant_reference": "pay_abc123"
      },
      "request_method": "",
      "request_path": "",
      "ip_address": null,
      "created_at": "2026-08-16T12:00:00Z"
    }
  ]
}
```

Postman Tests script:

```javascript
const data = pm.response.json();

pm.test("audit logs loaded", function () {
  pm.response.to.have.status(200);
});

pm.test("results array exists", function () {
  pm.expect(data.results).to.be.an("array");
});
```

Common failures:

| Status | Meaning |
| --- | --- |
| `401` | Missing or expired token |
| `403` | Logged-in user is not support |

## Full Manual Happy Path

Use this checklist for a complete Postman demo:

1. Set `PAYMOB_SIMULATION_MODE=True` in `.env`.
2. Restart the Django server if it was already running.
3. Run the seed-data shell command.
4. Copy `reservation_id` into Postman.
5. Login as customer.
6. Call `/api/auth/me/`.
7. Set a fresh `idempotency_key`.
8. Start payment.
9. Simulate successful payment.
10. Check payment status.
11. Login as organizer.
12. Check summary.
13. Check details.
14. Export CSV.
15. Export PDF.
16. Login as support.
17. Check audit logs.

Expected final result:

```text
PaymentAttempt status: SUCCESSFUL
Reservation status: CONFIRMED
Order exists
Ticket exists
Reconciliation exists
Organizer report includes the order
Audit logs include payment/order/notification events
```

## Troubleshooting

### 401 Unauthorized

Usually means:

- access token is missing;
- access token expired;
- wrong Postman environment is selected;
- Authorization tab is not set to Bearer Token.

Fix:

```text
Login again and save a fresh access_token.
```

### 403 Forbidden

Usually means:

- customer token used for organizer endpoint;
- organizer token used for customer endpoint;
- customer/organizer token used for support endpoint.

Fix:

```text
Login as the correct role.
```

### Reservation Expired

Reservation holds expire after the configured hold duration.

Fix:

```text
Run seed data again and use the new reservation_id.
```

### Pending Payment Already Exists

The reservation already has a pending payment attempt.

Fix:

```text
Use the existing payment_attempt_id, simulate success, or create fresh seed data.
```

### Paymob 502 On Start Payment

This happens when real Paymob mode is enabled but Paymob checkout cannot be created.

Fix for local testing:

```env
PAYMOB_SIMULATION_MODE=True
```

Then restart the server and try again.
