from rest_framework.response import Response
from rest_framework.views import APIView

from apps.accounts.permissions import IsOrganizer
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
