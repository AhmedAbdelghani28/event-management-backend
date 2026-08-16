# User Manual

## Purpose

This manual explains how different users interact with the Event Management Backend.

It is written for:

- customers;
- organizers;
- support users;
- testers;
- reviewers.

The project is a backend API, not a frontend application, so user actions are performed through API clients such as Postman, a frontend client, Django admin, or service-layer scripts.

## User Roles

The system has three roles:

| Role | Description |
| --- | --- |
| `CUSTOMER` | Reserves tickets and pays for reservations |
| `ORGANIZER` | Owns events and reviews sales/order reports |
| `SUPPORT` | Reviews audit logs and operational events |

Each role has different permissions.

## Current API Exposure Note

At the current project stage, these workflows are exposed through HTTP APIs:

- authentication;
- payment start;
- payment simulation;
- payment status;
- organizer reports;
- organizer CSV/PDF exports;
- support audit logs;
- Paymob webhook.

Event and reservation creation are implemented in service-layer logic, but public event/reservation API endpoints are not currently wired in `config/urls.py`.

For manual testing, seed data can be created through Django shell as shown in `docs/API_POSTMAN_GUIDE.md`.

## Customer Manual

Customers are users who reserve tickets and pay for them.

### Customer Goal

A customer wants to:

1. Log in.
2. Pay for an active reservation.
3. Confirm the payment result.
4. Receive tickets if payment succeeds.
5. Understand failure or expiration cases.

### Customer Login

Endpoint:

```text
POST /api/auth/login/
```

The customer provides username and password.

If login succeeds, the backend returns:

```text
access token
refresh token
```

The customer uses the access token for protected endpoints.

### Customer Profile

Endpoint:

```text
GET /api/auth/me/
```

This shows the logged-in user profile:

```text
id
username
email
first_name
last_name
role
```

The expected customer role is:

```text
CUSTOMER
```

### Reservation Requirement

Before paying, the customer must have an active reservation.

Reservation requirements:

- reservation belongs to the customer;
- reservation status is `ACTIVE`;
- reservation is not expired;
- reservation has held ticket inventory;
- no other pending payment attempt already exists for the reservation.

If the reservation expires, the held tickets are released.

### Start Payment

Endpoint:

```text
POST /api/payments/start/
```

The customer sends:

```text
reservation_id
Idempotency-Key header
```

The idempotency key protects the customer from duplicate payment-start requests.

If the same request is retried with the same key, the backend returns the existing payment attempt.

If a different payment request uses the same key, the backend rejects it.

### Checkout Result

If payment start succeeds, the backend returns:

```text
payment_attempt_id
merchant_reference
paymob_intention_id
client_secret
checkout_url
```

In real Paymob mode, the customer should be redirected to the Paymob checkout URL.

In simulation mode, the backend returns simulated checkout data and testers should use:

```text
POST /api/payments/simulate-success/
```

### Simulated Successful Payment

Endpoint:

```text
POST /api/payments/simulate-success/
```

This endpoint is only for local/sandbox testing.

It uses the real successful-payment finalization logic without calling Paymob.

If simulation succeeds:

```text
PaymentAttempt becomes SUCCESSFUL
Reservation becomes CONFIRMED
Order is created
Ticket rows are created
Reconciliation row is created
Order confirmation email is sent
Audit logs are recorded
```

### Check Payment Status

Endpoint:

```text
GET /api/payments/status/<payment_attempt_id>/
```

Customers use this endpoint to see:

```text
payment status
compensation status
merchant reference
Paymob intention ID
order details
ticket codes
```

If payment succeeded normally, the response includes an order and ticket list.

If payment succeeded late and compensation is required, the response has:

```text
payment_status = SUCCESSFUL
compensation_status = REQUIRED
order = null
```

### Customer Email Notifications

Customers may receive emails for:

| Event | Email |
| --- | --- |
| Order confirmed | Confirms order, event, ticket count, and paid amount |
| Payment failed | Tells the customer payment failed |
| Reservation expired | Tells the customer held tickets were released |

If the customer account has no email address, the email is skipped and an audit log is recorded.

### Customer Common Problems

#### Reservation Expired

Meaning:

```text
The reservation hold time passed before payment was completed.
```

Result:

```text
Held tickets are released.
Payment cannot start normally.
```

Fix:

```text
Create a new reservation.
```

#### Pending Payment Already Exists

Meaning:

```text
The reservation already has a pending payment attempt.
```

Fix:

```text
Use the existing payment attempt or wait for it to fail/complete.
```

#### Token Expired

Meaning:

```text
The JWT access token expired.
```

Fix:

```text
Use refresh token or log in again.
```

## Organizer Manual

Organizers are users who own events and need to understand sales, ticket counts, platform fees, and net amounts.

### Organizer Goal

An organizer wants to:

1. Log in.
2. View total sales summary.
3. View detailed order rows.
4. Filter reports by date or event.
5. Export details as CSV.
6. Export details as PDF.
7. Understand gross, fee, and net amounts.

### Organizer Login

Endpoint:

```text
POST /api/auth/login/
```

The organizer provides username and password.

After login, the access token must belong to a user with role:

```text
ORGANIZER
```

Use:

```text
GET /api/auth/me/
```

to confirm the current user role.

### Organizer Data Scope

Organizers can only see orders for events they own.

The backend scopes reports through this relationship:

```text
Order
  -> Reservation
    -> TicketType
      -> Event
        -> Organizer
```

This means:

```text
Organizer A cannot see Organizer B's sales.
```

### Sales Summary

Endpoint:

```text
GET /api/orders/organizer/summary/
```

The summary shows:

```text
order_count
ticket_count
gross_amount_cents
platform_fee_cents
organizer_net_cents
```

Meaning of each field:

| Field | Meaning |
| --- | --- |
| `order_count` | Number of confirmed orders |
| `ticket_count` | Number of issued tickets |
| `gross_amount_cents` | Total amount paid by customers |
| `platform_fee_cents` | Total platform fees |
| `organizer_net_cents` | Amount owed to organizer before external settlement rules |

Money is stored in cents.

Example:

```text
1000 cents = 10.00 EGP
```

### Order Details

Endpoint:

```text
GET /api/orders/organizer/details/
```

The details endpoint returns one row per order.

Each row includes:

```text
order ID
order status
creation time
event ID
event title
ticket type
customer username
quantity
ticket count
gross amount
platform fee
organizer net amount
payment attempt ID
payment status
merchant reference
```

This view is useful when an organizer needs to inspect individual sales.

### Report Filters

Organizer report endpoints support:

```text
created_at_from
created_at_to
event_id
```

Example date filter:

```text
/api/orders/organizer/summary/?created_at_from=2026-08-16T00:00:00Z
```

Example event filter:

```text
/api/orders/organizer/details/?event_id=1
```

Combined example:

```text
/api/orders/organizer/details/?event_id=1&created_at_from=2026-08-16T00:00:00Z
```

Invalid filters return a validation error.

### CSV Export

Endpoint:

```text
GET /api/orders/organizer/details.csv
```

The CSV export is useful for:

- spreadsheet analysis;
- accounting review;
- sharing with finance teams;
- offline reporting.

The CSV contains the same order detail fields returned by the JSON details endpoint.

In Postman, use:

```text
Send and Download
```

to save the file.

### PDF Export

Endpoint:

```text
GET /api/orders/organizer/details.pdf
```

The PDF export is useful for:

- printable reports;
- formal review;
- simple sharing with non-technical users.

The PDF is generated as a table with order, event, ticket, customer, and money fields.

In Postman, use:

```text
Send and Download
```

to save the file.

### Understanding Platform Fee

The platform fee is currently fixed:

```text
500 cents
```

The fee is capped at the gross order amount.

Formula:

```text
platform_fee_cents = min(500, gross_amount_cents)
organizer_net_cents = gross_amount_cents - platform_fee_cents
```

Example:

```text
gross_amount_cents = 1000
platform_fee_cents = 500
organizer_net_cents = 500
```

Small order example:

```text
gross_amount_cents = 300
platform_fee_cents = 300
organizer_net_cents = 0
```

### Organizer Common Problems

#### 403 Forbidden

Meaning:

```text
The logged-in user is not an organizer.
```

Fix:

```text
Log in with an ORGANIZER account.
```

#### Empty Report

Meaning:

```text
No confirmed orders exist for this organizer's events, or filters exclude all results.
```

Fix:

```text
Create a successful customer payment for one of the organizer's events.
Remove filters and try again.
```

#### Invalid Date Filter

Meaning:

```text
created_at_from or created_at_to is not a valid ISO 8601 datetime.
```

Fix:

```text
Use a value like 2026-08-16T00:00:00Z.
```

## Support Manual

Support users are internal users who review operational activity through audit logs.

### Support Goal

A support user wants to:

1. Log in.
2. Confirm they have support role.
3. Review recent audit logs.
4. Understand what happened during customer, payment, order, reservation, webhook, and notification workflows.

### Support Login

Endpoint:

```text
POST /api/auth/login/
```

After login, the access token must belong to a user with role:

```text
SUPPORT
```

Use:

```text
GET /api/auth/me/
```

to confirm the current user role.

### Audit Log Access

Endpoint:

```text
GET /api/audit/logs/
```

Only support users can access this endpoint.

The endpoint returns the latest 100 audit logs.

Logs are ordered by newest first.

### Audit Log Fields

Each audit log can include:

```text
id
actor_id
actor_username
action
target_type
target_id
metadata
request_method
request_path
ip_address
created_at
```

### Understanding Audit Actions

Common API request actions:

```text
api.post
api.put
api.patch
api.delete
```

Common reservation actions:

```text
reservation.created
reservation.cancelled
reservation.expired
```

Common payment actions:

```text
payment.attempt.started
paymob.webhook.success
paymob.webhook.failed
paymob.webhook.ignored
```

Common order actions:

```text
order.created
```

Common notification actions:

```text
notification.order_confirmation.sent
notification.order_confirmation.skipped
notification.payment_failed.sent
notification.payment_failed.skipped
notification.reservation_expired.sent
notification.reservation_expired.skipped
```

### What Support Should Check

#### Customer Says Payment Started But No Order Exists

Check audit logs for:

```text
payment.attempt.started
paymob.webhook.success
paymob.webhook.failed
paymob.webhook.ignored
order.created
```

Possible explanations:

- payment is still pending;
- Paymob sent a failed callback;
- Paymob callback was ignored because it was pending/non-final;
- payment succeeded late and compensation is required;
- webhook did not arrive;
- webhook failed validation.

#### Customer Says They Paid But Tickets Are Missing

Check:

```text
paymob.webhook.success
order.created
payment compensation status
```

If payment succeeded but compensation is required:

```text
No order is created.
No tickets are created.
Manual compensation/refund may be needed.
```

#### Customer Says Reservation Expired

Check audit logs for:

```text
reservation.expired
notification.reservation_expired.sent
notification.reservation_expired.skipped
```

This confirms whether the expiration process released the held tickets.

#### Customer Says Email Did Not Arrive

Check notification audit actions.

If action ends with:

```text
.skipped
```

then the likely reason is:

```text
missing_customer_email
```

If action ends with:

```text
.sent
```

then the backend attempted to send the email.

For local development, emails may be printed to the terminal instead of going to a real inbox.

### Support Common Problems

#### 403 Forbidden

Meaning:

```text
The logged-in user is not support.
```

Fix:

```text
Log in with a SUPPORT account.
```

#### Audit Logs Empty

Meaning:

```text
No logged write/domain activity exists yet.
```

Fix:

```text
Run a payment flow or create/cancel/expire reservations, then check again.
```

#### Cannot See Full History

The current audit endpoint returns the latest 100 logs.

For deeper production usage, pagination and filters could be added later.

## Manual Testing Summary

For a full manual demo:

1. Create seed data.
2. Login as customer.
3. Start payment.
4. Simulate successful payment.
5. Check payment status and ticket codes.
6. Login as organizer.
7. Review sales summary.
8. Review order details.
9. Export CSV.
10. Export PDF.
11. Login as support.
12. Review audit logs.

Expected successful demo result:

```text
Customer sees SUCCESSFUL payment and ticket codes.
Organizer sees sales summary and order details.
Support sees audit trail for payment, order, and notification events.
```

