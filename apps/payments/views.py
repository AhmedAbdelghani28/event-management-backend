from django.core.exceptions import ValidationError as DjangoValidationError
from rest_framework import status
from rest_framework.permissions import AllowAny
from rest_framework.response import Response
from rest_framework.views import APIView

from apps.accounts.permissions import IsCustomer
from apps.reservations.models import Reservation
from .models import PaymentAttempt
from .providers.paymob import (
    PaymobClientError,
    build_unified_checkout_url,
    verify_transaction_hmac,
)
from .services import (
    create_paymob_payment_intention,
    process_paymob_transaction_webhook,
    start_payment_attempt,
)


def _validation_error_detail(error):
    if hasattr(error, "message_dict"):
        return error.message_dict

    if hasattr(error, "messages"):
        return {"detail": error.messages}

    return {"detail": str(error)}


class StartPaymentView(APIView):
    permission_classes = [IsCustomer]

    def post(self, request):
        reservation_id = request.data.get("reservation_id")
        idempotency_key = (
            request.headers.get("Idempotency-Key")
            or request.data.get("idempotency_key")
            or ""
        ).strip()

        if not reservation_id:
            return Response(
                {"reservation_id": "Reservation ID is required."},
                status=status.HTTP_400_BAD_REQUEST,
            )

        try:
            reservation = (
                Reservation.objects
                .select_related(
                    "customer",
                    "ticket_type",
                    "ticket_type__event",
                )
                .get(pk=reservation_id)
            )

            payment_attempt = start_payment_attempt(
                reservation=reservation,
                customer=request.user,
                idempotency_key=idempotency_key,
            )

            intention = create_paymob_payment_intention(
                payment_attempt=payment_attempt,
            )
        except Reservation.DoesNotExist:
            return Response(
                {"reservation_id": "Reservation was not found."},
                status=status.HTTP_404_NOT_FOUND,
            )
        except DjangoValidationError as error:
            return Response(
                _validation_error_detail(error),
                status=status.HTTP_400_BAD_REQUEST,
            )
        except PaymobClientError:
            return Response(
                {"payment": "Unable to start Paymob checkout."},
                status=status.HTTP_502_BAD_GATEWAY,
            )

        return Response(
            {
                "payment_attempt_id": payment_attempt.id,
                "merchant_reference": payment_attempt.merchant_reference,
                "paymob_intention_id": intention.intention_id,
                "client_secret": intention.client_secret,
                "checkout_url": build_unified_checkout_url(
                    client_secret=intention.client_secret,
                ),
            },
            status=status.HTTP_201_CREATED,
        )


class PaymobWebhookView(APIView):
    permission_classes = [AllowAny]

    def post(self, request):
        received_hmac = request.query_params.get("hmac", "")

        if not verify_transaction_hmac(
            payload=request.data,
            received_hmac=received_hmac,
        ):
            return Response(
                {"detail": "Invalid Paymob HMAC."},
                status=status.HTTP_400_BAD_REQUEST,
            )

        try:
            result = process_paymob_transaction_webhook(
                payload=request.data,
            )
        except PaymentAttempt.DoesNotExist:
            return Response(
                {"detail": "Payment attempt was not found."},
                status=status.HTTP_404_NOT_FOUND,
            )
        except DjangoValidationError as error:
            return Response(
                _validation_error_detail(error),
                status=status.HTTP_400_BAD_REQUEST,
            )

        return Response(
            {
                "detail": "Paymob webhook processed.",
                "processed": result["processed"],
            },
            status=status.HTTP_202_ACCEPTED,
        )
