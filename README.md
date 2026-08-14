# Event Management Backend

Django REST backend for event ticket reservations, payments, orders, and reconciliation.

## Stack

- Django + Django REST Framework
- PostgreSQL
- Docker Compose
- RabbitMQ
- Celery + Celery Beat
- JWT authentication
- Paymob payment integration

## Paymob Simulation Mode

Use simulation mode when Paymob sandbox onboarding is not ready yet.

In `.env`:

```env
PAYMOB_SIMULATION_MODE=True
```

Simulation mode keeps the real backend payment flow, but skips external Paymob HTTP calls:

1. `POST /api/payments/start/`
2. Backend creates a `PaymentAttempt`
3. Backend creates a simulated Paymob intention/client secret
4. `POST /api/payments/simulate-success/`
5. Backend runs the real successful-payment finalization
6. `GET /api/payments/status/<payment_attempt_id>/`
7. Response includes payment status, order, and tickets

### Start Simulated Checkout

```http
POST /api/payments/start/
Authorization: Bearer <access_token>
Idempotency-Key: <unique_key>
Content-Type: application/json

{
  "reservation_id": 1
}
```

### Simulate Successful Payment

```http
POST /api/payments/simulate-success/
Authorization: Bearer <access_token>
Content-Type: application/json

{
  "payment_attempt_id": 1
}
```

### Check Payment Result

```http
GET /api/payments/status/1/
Authorization: Bearer <access_token>
```

## Tests

```bash
python manage.py test
```
