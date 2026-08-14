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
    simulate_successful_paymob_payment,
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


class SimulateSuccessfulPaymentView(APIView):
    permission_classes = [IsCustomer]

    def post(self, request):
        payment_attempt_id = request.data.get("payment_attempt_id")

        if not payment_attempt_id:
            return Response(
                {"payment_attempt_id": "Payment attempt ID is required."},
                status=status.HTTP_400_BAD_REQUEST,
            )

        try:
            payment_attempt = (
                PaymentAttempt.objects
                .select_related("reservation")
                .get(pk=payment_attempt_id)
            )

            if payment_attempt.reservation.customer_id != request.user.id:
                return Response(
                    {
                        "payment":
                            "You cannot simulate another customer's payment."
                    },
                    status=status.HTTP_403_FORBIDDEN,
                )

            order = simulate_successful_paymob_payment(
                payment_attempt=payment_attempt,
            )
        except PaymentAttempt.DoesNotExist:
            return Response(
                {"payment_attempt_id": "Payment attempt was not found."},
                status=status.HTTP_404_NOT_FOUND,
            )
        except DjangoValidationError as error:
            return Response(
                _validation_error_detail(error),
                status=status.HTTP_400_BAD_REQUEST,
            )

        payment_attempt.refresh_from_db()

        return Response(
            {
                "payment_attempt_id": payment_attempt.id,
                "payment_status": payment_attempt.status,
                "compensation_status": payment_attempt.compensation_status,
                "order_id": order.id if order else None,
            },
            status=status.HTTP_200_OK,
        )


class PaymentStatusView(APIView):
    permission_classes = [IsCustomer]

    def get(self, request, payment_attempt_id):
        try:
            payment_attempt = (
                PaymentAttempt.objects
                .select_related("reservation", "order")
                .prefetch_related("order__tickets")
                .get(pk=payment_attempt_id)
            )
        except PaymentAttempt.DoesNotExist:
            return Response(
                {"payment_attempt_id": "Payment attempt was not found."},
                status=status.HTTP_404_NOT_FOUND,
            )

        if payment_attempt.reservation.customer_id != request.user.id:
            return Response(
                {
                    "payment":
                        "You cannot view another customer's payment."
                },
                status=status.HTTP_403_FORBIDDEN,
            )

        order = getattr(payment_attempt, "order", None)
        order_data = None

        if order:
            tickets = order.tickets.all()
            order_data = {
                "id": order.id,
                "status": order.status,
                "gross_amount_cents": order.gross_amount_cents,
                "platform_fee_cents": order.platform_fee_cents,
                "organizer_net_cents": order.organizer_net_cents,
                "ticket_count": len(tickets),
                "tickets": [
                    {
                        "id": ticket.id,
                        "code": ticket.code,
                        "status": ticket.status,
                    }
                    for ticket in tickets
                ],
            }

        return Response(
            {
                "payment_attempt_id": payment_attempt.id,
                "payment_status": payment_attempt.status,
                "compensation_status": payment_attempt.compensation_status,
                "merchant_reference": payment_attempt.merchant_reference,
                "paymob_intention_id": payment_attempt.paymob_intention_id,
                "order": order_data,
            },
            status=status.HTTP_200_OK,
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
