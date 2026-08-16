# Paymob Integration Guide

## Purpose

This guide explains how Paymob is integrated into the Event Management Backend.

It covers:

- official Paymob documentation links;
- required Paymob dashboard credentials;
- real Paymob mode;
- local simulation mode;
- payment intention creation;
- Unified Checkout;
- webhook and HMAC behavior;
- troubleshooting common Paymob problems.

## Official Paymob Documentation

Use these Paymob documentation pages as the source of truth:

```text
https://developers.paymob.com/paymob-docs
https://developers.paymob.com/paymob-docs/integration-paths/apis
https://developers.paymob.com/paymob-docs/developers/intention-apis/create-intention
https://developers.paymob.com/paymob-docs/developers/checkout-experiences
```

Important note:

```text
Paymob APIs and dashboard behavior can change.
Always re-check the official docs before changing provider request payloads.
```

## Current Project Integration Style

The project uses:

```text
Python backend
Django service layer
Paymob Intention API
Unified Checkout redirection
Webhook callback processing
HMAC verification
```

High-level flow:

```text
Customer starts payment
  -> Backend creates local PaymentAttempt
  -> Backend creates Paymob Payment Intention
  -> Backend returns client_secret and checkout_url
  -> Customer pays through Paymob Unified Checkout
  -> Paymob sends webhook
  -> Backend verifies HMAC
  -> Backend finalizes payment
  -> Backend creates order, tickets, and reconciliation
```

## Architecture Rule

Do not make Paymob HTTP requests while a database transaction is open.

The project follows this rule:

```text
start_payment_attempt
  -> database transaction creates local PaymentAttempt
  -> transaction closes

create_paymob_payment_intention
  -> external Paymob HTTP request happens after the transaction
```

This prevents database locks from being held while waiting for Paymob.

## Paymob Credentials

The project uses these settings:

```text
PAYMOB_SECRET_KEY
PAYMOB_PUBLIC_KEY
PAYMOB_INTEGRATION_ID
PAYMOB_HMAC_SECRET
PAYMOB_SIMULATION_MODE
```

Optional settings:

```text
PAYMOB_BASE_URL
PAYMOB_CURRENCY
PAYMOB_BILLING_COUNTRY
PAYMOB_DEFAULT_BILLING_PHONE_NUMBER
```

Never commit real Paymob credentials.

Store local credentials in:

```text
.env
```

Keep placeholders only in:

```text
.env.example
```

## Dashboard Checklist

In the Paymob dashboard, confirm:

1. Test mode is enabled for sandbox testing.
2. Secret key exists.
3. Public key exists.
4. HMAC secret exists.
5. A payment integration exists for the payment method you want to test.
6. The integration ID is copied exactly into `PAYMOB_INTEGRATION_ID`.
7. Webhook/callback URL is configured when testing real callbacks.

For Egypt dashboard testing, the payment integration is usually found under:

```text
Developers -> Payment Integrations
```

## Real Paymob Mode

Use real mode when your Paymob dashboard is ready and the integration ID works with the Intention API.

Environment:

```env
PAYMOB_SIMULATION_MODE=False
PAYMOB_SECRET_KEY=<paymob-secret-key>
PAYMOB_PUBLIC_KEY=<paymob-public-key>
PAYMOB_INTEGRATION_ID=<paymob-integration-id>
PAYMOB_HMAC_SECRET=<paymob-hmac-secret>
```

Default Paymob base URL in the project:

```text
https://accept.paymob.com
```

Default currency:

```text
EGP
```

## Simulation Mode

Use simulation mode for local development and demos.

Environment:

```env
PAYMOB_SIMULATION_MODE=True
```

Simulation mode:

- does not call Paymob over HTTP;
- creates a real local `PaymentAttempt`;
- creates a simulated intention ID;
- creates a simulated client secret;
- lets you call the simulate-success API;
- uses the real payment finalization logic.

This means simulation mode still tests:

- reservation confirmation;
- inventory movement from held to sold;
- order creation;
- ticket creation;
- reconciliation creation;
- audit logging;
- email notification calls.

Use simulation mode when:

- Paymob sandbox onboarding is incomplete;
- the integration ID returns provider errors;
- you want deterministic local testing;
- you want to demo the backend without external payment dependencies.

## First Local Paymob Test Recommendation

For local project review, start with:

```env
PAYMOB_SIMULATION_MODE=True
```

Then follow:

```text
docs/API_POSTMAN_GUIDE.md
```

After simulation works end-to-end, switch to real Paymob mode and test with the dashboard sandbox.

## Create Payment Intention

Paymob's API flow starts when the backend creates a payment intention.

In this project, that logic lives in:

```text
apps/payments/providers/paymob.py
apps/payments/services.py
```

Provider class:

```text
PaymobClient
```

Service function:

```text
create_paymob_payment_intention
```

### Request Endpoint

The project calls:

```http
POST <PAYMOB_BASE_URL>/v1/intention/
```

Default base URL:

```text
https://accept.paymob.com
```

Full default URL:

```text
https://accept.paymob.com/v1/intention/
```

### Request Headers

The request uses the Paymob secret key:

```http
Authorization: Token <PAYMOB_SECRET_KEY>
Content-Type: application/json
```

### Request Payload

The provider sends:

```json
{
  "amount": 1000,
  "currency": "EGP",
  "payment_methods": [123456],
  "items": [],
  "billing_data": {},
  "customer": {},
  "special_reference": "pay_abc123",
  "extras": {}
}
```

In the project, these values come from `PaymentAttempt` and related reservation data.

### amount

Project source:

```text
payment_attempt.amount_cents
```

Formula:

```text
reservation.quantity * reservation.ticket_type.price_cents
```

### currency

Project setting:

```text
PAYMOB_CURRENCY
```

Default:

```text
EGP
```

### payment_methods

Project setting:

```text
PAYMOB_INTEGRATION_ID
```

The provider sends this as an integer inside a list:

```json
"payment_methods": [123456]
```

If Paymob returns an error saying the integration ID does not exist, check:

- the integration ID was copied correctly;
- the integration belongs to the same dashboard/account as the keys;
- test keys are used with test integration IDs;
- live keys are used with live integration IDs;
- the integration is compatible with Paymob's Intention API;
- the dashboard account is fully ready for sandbox API use.

### special_reference

Project source:

```text
payment_attempt.merchant_reference
```

Example:

```text
pay_abc123
```

This is very important because Paymob callbacks later use this reference to connect the provider transaction back to the local `PaymentAttempt`.

### billing_data

Project builder:

```text
_build_paymob_billing_data
```

Fields:

```text
first_name
last_name
email
phone_number
apartment
floor
street
building
shipping_method
postal_code
city
country
state
```

The project uses `"NA"` for unused address fields.

Customer email is required.

Phone number comes from:

```text
PAYMOB_DEFAULT_BILLING_PHONE_NUMBER
```

Default:

```text
NA
```

For stricter real Paymob testing, configure a real test phone number.

### customer

Project builder:

```text
_build_paymob_customer
```

Fields:

```text
first_name
last_name
email
```

If customer first name is missing, the project uses:

```text
username
```

If customer last name is missing, the project uses:

```text
Customer
```

### items

Project builder:

```text
_build_paymob_items
```

Item name shape:

```text
<event title> - <ticket type name>
```

Item description shape:

```text
<quantity> ticket(s) for <event title>
```

### extras

The project sends local IDs in `extras`:

```text
payment_attempt_id
reservation_id
ticket_type_id
event_id
```

These are useful for debugging in Paymob dashboard logs or callback payloads.

## Intention Response

Paymob should return a response containing:

```text
client_secret
```

The project stores:

```text
paymob_intention_id
paymob_client_secret
```

on the local `PaymentAttempt`.

If a client secret already exists, the service reuses it instead of creating another Paymob intention.

This protects checkout creation from duplicate provider calls.

## Unified Checkout

After creating an intention, the backend builds a checkout URL.

Function:

```text
build_unified_checkout_url
```

### Real Mode Checkout URL

Real mode URL shape:

```text
<PAYMOB_BASE_URL>/unifiedcheckout/?publicKey=<PAYMOB_PUBLIC_KEY>&clientSecret=<client_secret>
```

Default shape:

```text
https://accept.paymob.com/unifiedcheckout/?publicKey=<PAYMOB_PUBLIC_KEY>&clientSecret=<client_secret>
```

The backend returns this URL from:

```text
POST /api/payments/start/
```

Frontend behavior:

```text
Redirect the customer to checkout_url.
```

### Simulation Mode Checkout URL

Simulation mode URL shape:

```text
http://localhost:8000/payments/simulated-checkout/?clientSecret=<client_secret>&simulated=true
```

This URL is informational only.

For local simulation, use:

```text
POST /api/payments/simulate-success/
```

to trigger the real backend finalization logic.

## Start Payment API And Paymob

The project endpoint is:

```text
POST /api/payments/start/
```

This endpoint does two things:

1. Creates or reuses a local `PaymentAttempt`.
2. Creates or reuses Paymob checkout data.

Successful response:

```json
{
  "payment_attempt_id": 1,
  "merchant_reference": "pay_abc123",
  "paymob_intention_id": "12345",
  "client_secret": "client_secret_value",
  "checkout_url": "https://accept.paymob.com/unifiedcheckout/?publicKey=...&clientSecret=..."
}
```

In real mode, the user pays through the returned checkout URL.

In simulation mode, call:

```text
POST /api/payments/simulate-success/
```

## Webhook Processing

Paymob sends transaction callbacks to the backend after payment processing.

Project webhook endpoint:

```text
POST /api/payments/paymob/webhook/
```

The webhook route is public because Paymob needs to call it.

Security comes from HMAC verification.

## Webhook Source Of Truth

The webhook should be treated as the source of truth for final payment status.

Do not mark a payment successful only because:

- the customer returned to a redirect URL;
- frontend checkout said success;
- a client-side response looked successful.

The backend should trust a payment result only after:

```text
Paymob callback received
HMAC verified
amount validated
integration ID validated
merchant reference matched
```

## HMAC Verification

HMAC verification lives in:

```text
apps/payments/providers/paymob.py
```

Functions:

```text
compute_transaction_hmac
verify_transaction_hmac
```

Setting:

```text
PAYMOB_HMAC_SECRET
```

The webhook view reads the received HMAC from:

```text
request query parameter: hmac
```

Example:

```text
/api/payments/paymob/webhook/?hmac=<received_hmac>
```

If HMAC is missing or invalid:

```http
400 Bad Request
```

## HMAC Fields

The project computes the transaction HMAC from these fields:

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

Important spelling:

```text
error_occured
```

Paymob uses this spelling, so the project intentionally uses it too.

Boolean values are converted to:

```text
true
false
```

Missing values become empty strings.

The project compares HMAC values with:

```text
hmac.compare_digest
```

## Webhook Business Validation

After HMAC succeeds, the payment service validates:

### Merchant Reference

The service reads merchant reference from:

```text
order.merchant_order_id
order.special_reference
transaction.merchant_order_id
transaction.special_reference
```

It uses that value to find:

```text
PaymentAttempt.merchant_reference
```

### Amount

Callback amount must equal:

```text
PaymentAttempt.amount_cents
```

If not:

```http
400 Bad Request
```

### Integration ID

Callback integration ID must equal:

```text
PAYMOB_INTEGRATION_ID
```

If not:

```http
400 Bad Request
```

## Successful Webhook

The project treats a transaction as successful when:

```text
success is True
pending is False
is_refunded is not True
is_voided is not True
```

Then it calls:

```text
finalize_successful_payment
```

Normal successful result:

```text
PaymentAttempt -> SUCCESSFUL
Reservation -> CONFIRMED
held_quantity decreases
sold_quantity increases
Order created
Tickets created
Reconciliation created
```

Audit action:

```text
paymob.webhook.success
```

## Failed Webhook

The project treats a transaction as failed when:

```text
success is False
pending is False
```

Then it calls:

```text
mark_payment_attempt_failed
```

Result:

```text
PaymentAttempt -> FAILED
```

Audit action:

```text
paymob.webhook.failed
```

Notification:

```text
send_payment_failed_email
```

## Ignored Webhook

If the callback is not final success and not final failure, the project ignores it.

Example:

```text
pending callback
```

Audit action:

```text
paymob.webhook.ignored
```

Response still indicates the webhook was accepted and processed as non-final:

```text
processed = False
```

## Duplicate Webhooks

Paymob may retry callbacks.

The project handles duplicate success callbacks idempotently.

If the same Paymob transaction ID is received again:

```text
existing order is returned
no duplicate order is created
no duplicate tickets are created
```

If a different transaction ID arrives after the payment attempt is already successful:

```text
ValidationError
```

## Late Successful Payment

A late success can happen when Paymob reports success after the reservation is already expired or cancelled.

In this case:

```text
PaymentAttempt -> SUCCESSFUL
CompensationStatus -> REQUIRED
No order created
No tickets created
Inventory is not sold
```

If the reservation was active but already expired, the project releases the held inventory and marks the reservation expired.

This protects inventory correctness while preserving the fact that a provider-side payment succeeded.

## Webhook URL Setup

For local development, `localhost` cannot receive real Paymob webhooks from the internet.

Use one of these approaches:

- deploy the backend to a public HTTPS environment;
- use a secure tunnel such as ngrok;
- use Paymob sandbox webhook tools if available in the dashboard.

Example public webhook URL:

```text
https://your-domain.example.com/api/payments/paymob/webhook/
```

Dashboard callback fields may include:

```text
notification URL
webhook URL
processed callback URL
response callback URL
redirection URL
```

Use Paymob's current dashboard labels and official docs as source of truth because labels may change.

## Common Paymob Problems

### 404 Integration ID Does Not Exist

Meaning:

```text
Paymob did not recognize the integration ID for this account/API mode.
```

Check:

- integration ID copied exactly from dashboard;
- integration belongs to the same account as the secret key;
- test mode key is paired with a test-mode integration;
- live mode key is paired with a live-mode integration;
- selected payment integration supports Intention API;
- merchant/dashboard onboarding is complete enough for sandbox API use.

Local workaround:

```env
PAYMOB_SIMULATION_MODE=True
```

### 401 Unauthorized From Paymob

Meaning:

```text
Secret key is missing, invalid, or from the wrong environment.
```

Check:

- `PAYMOB_SECRET_KEY`;
- test vs live mode;
- whitespace around environment variable values;
- server was restarted after changing `.env`.

### Missing client_secret

Meaning:

```text
Paymob response did not include the required checkout client secret.
```

Check:

- Paymob response body;
- request payload;
- amount/currency/payment method values;
- dashboard configuration.

### Invalid HMAC

Meaning:

```text
Callback cannot be trusted.
```

Check:

- correct `PAYMOB_HMAC_SECRET`;
- exact callback payload;
- exact field names;
- `error_occured` spelling;
- boolean formatting;
- test/live environment mismatch.

### Amount Mismatch

Meaning:

```text
Paymob callback amount does not match local PaymentAttempt amount.
```

This is rejected to prevent fulfilling the wrong amount.

Check:

- local reservation quantity;
- ticket price;
- Paymob amount;
- whether the callback belongs to the same merchant reference.

### Wrong Integration ID

Meaning:

```text
Callback integration ID does not match PAYMOB_INTEGRATION_ID.
```

This is rejected to avoid accepting callbacks for the wrong provider integration.

## Recommended Testing Path

For project review:

1. Use simulation mode first.
2. Verify payment start.
3. Verify simulated success.
4. Verify payment status includes order and tickets.
5. Verify organizer reports.
6. Verify audit logs.
7. Switch to real Paymob mode only after dashboard credentials are confirmed.
8. Test real Paymob intention creation.
9. Test real checkout with sandbox card data from Paymob.
10. Test real webhook delivery to a public HTTPS URL.

