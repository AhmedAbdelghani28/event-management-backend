# Documentation Index

This folder contains the detailed documentation for the Event Management Backend.

## Start Here

Read the project README first:

```text
../README.md
```

The README explains:

- project purpose;
- setup;
- environment variables;
- Docker usage;
- API overview;
- testing commands.

## Documentation Files

| File | Purpose |
| --- | --- |
| `TECHNICAL_DOCUMENTATION.md` | Deep technical explanation of models, services, workflows, infrastructure, and tests |
| `API_POSTMAN_GUIDE.md` | Manual API testing guide for Postman |
| `USER_MANUAL.md` | User guide for customers, organizers, and support users |
| `PAYMOB_GUIDE.md` | Paymob real mode, simulation mode, webhook, HMAC, and troubleshooting guide |

## Recommended Reading Order

1. `../README.md`
2. `TECHNICAL_DOCUMENTATION.md`
3. `API_POSTMAN_GUIDE.md`
4. `USER_MANUAL.md`
5. `PAYMOB_GUIDE.md`

## Quick Project Summary

The backend includes:

- JWT authentication;
- customer, organizer, and support roles;
- event and ticket inventory domain logic;
- reservation holds and expiration;
- payment attempts;
- Paymob payment intention integration;
- Paymob simulation mode;
- Paymob webhook HMAC verification;
- order and ticket creation;
- reconciliation records;
- organizer sales reports;
- CSV/PDF exports;
- audit logging;
- email notifications;
- Celery and RabbitMQ background processing;
- Docker Compose infrastructure.

