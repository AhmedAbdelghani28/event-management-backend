import csv

from django.http import HttpResponse
from django.utils import timezone
from django.utils.dateparse import parse_datetime
from rest_framework import status
from rest_framework.response import Response
from rest_framework.views import APIView

from apps.accounts.permissions import IsOrganizer
from .reports import build_organizer_order_details_pdf
from .services import (
    get_organizer_order_details,
    get_organizer_order_summary,
)


def _parse_order_report_filters(request):
    filters = {}

    for param_name in ("created_at_from", "created_at_to"):
        value = request.query_params.get(param_name)

        if not value:
            continue

        parsed_value = parse_datetime(value)

        if parsed_value is None:
            return None, Response(
                {
                    param_name:
                        "Enter a valid ISO 8601 datetime."
                },
                status=status.HTTP_400_BAD_REQUEST,
            )

        if timezone.is_naive(parsed_value):
            parsed_value = timezone.make_aware(parsed_value)

        filters[param_name] = parsed_value

    event_id = request.query_params.get("event_id")

    if event_id:
        try:
            filters["event_id"] = int(event_id)
        except ValueError:
            return None, Response(
                {
                    "event_id": "Enter a valid integer."
                },
                status=status.HTTP_400_BAD_REQUEST,
            )

    return filters, None


class OrganizerOrderSummaryView(APIView):
    permission_classes = [IsOrganizer]

    def get(self, request):
        filters, error_response = _parse_order_report_filters(request)

        if error_response:
            return error_response

        return Response(
            get_organizer_order_summary(
                organizer=request.user,
                **filters,
            )
        )


class OrganizerOrderDetailsView(APIView):
    permission_classes = [IsOrganizer]

    def get(self, request):
        filters, error_response = _parse_order_report_filters(request)

        if error_response:
            return error_response

        return Response(
            {
                "results": get_organizer_order_details(
                    organizer=request.user,
                    **filters,
                )
            }
        )


class OrganizerOrderDetailsCsvView(APIView):
    permission_classes = [IsOrganizer]

    def get(self, request):
        filters, error_response = _parse_order_report_filters(request)

        if error_response:
            return error_response

        response = HttpResponse(content_type="text/csv")
        response["Content-Disposition"] = (
            'attachment; filename="organizer-order-details.csv"'
        )

        writer = csv.writer(response)
        writer.writerow(
            [
                "order_id",
                "order_status",
                "created_at",
                "event_id",
                "event_title",
                "ticket_type_id",
                "ticket_type_name",
                "customer_id",
                "customer_username",
                "quantity",
                "ticket_count",
                "gross_amount_cents",
                "platform_fee_cents",
                "organizer_net_cents",
                "payment_attempt_id",
                "payment_status",
                "merchant_reference",
            ]
        )

        for detail in get_organizer_order_details(
            organizer=request.user,
            **filters,
        ):
            writer.writerow(
                [
                    detail["order_id"],
                    detail["order_status"],
                    detail["created_at"].isoformat(),
                    detail["event_id"],
                    detail["event_title"],
                    detail["ticket_type_id"],
                    detail["ticket_type_name"],
                    detail["customer_id"],
                    detail["customer_username"],
                    detail["quantity"],
                    detail["ticket_count"],
                    detail["gross_amount_cents"],
                    detail["platform_fee_cents"],
                    detail["organizer_net_cents"],
                    detail["payment_attempt_id"],
                    detail["payment_status"],
                    detail["merchant_reference"],
                ]
            )

        return response


class OrganizerOrderDetailsPdfView(APIView):
    permission_classes = [IsOrganizer]

    def get(self, request):
        filters, error_response = _parse_order_report_filters(request)

        if error_response:
            return error_response

        pdf_bytes = build_organizer_order_details_pdf(
            details=get_organizer_order_details(
                organizer=request.user,
                **filters,
            )
        )
        response = HttpResponse(
            pdf_bytes,
            content_type="application/pdf",
        )
        response["Content-Disposition"] = (
            'attachment; filename="organizer-order-details.pdf"'
        )

        return response
