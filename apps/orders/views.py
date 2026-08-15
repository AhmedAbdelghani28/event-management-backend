import csv

from django.http import HttpResponse
from rest_framework.response import Response
from rest_framework.views import APIView

from apps.accounts.permissions import IsOrganizer
from .reports import build_organizer_order_details_pdf
from .services import (
    get_organizer_order_details,
    get_organizer_order_summary,
)


class OrganizerOrderSummaryView(APIView):
    permission_classes = [IsOrganizer]

    def get(self, request):
        return Response(
            get_organizer_order_summary(
                organizer=request.user,
            )
        )


class OrganizerOrderDetailsView(APIView):
    permission_classes = [IsOrganizer]

    def get(self, request):
        return Response(
            {
                "results": get_organizer_order_details(
                    organizer=request.user,
                )
            }
        )


class OrganizerOrderDetailsCsvView(APIView):
    permission_classes = [IsOrganizer]

    def get(self, request):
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
        pdf_bytes = build_organizer_order_details_pdf(
            details=get_organizer_order_details(
                organizer=request.user,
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
