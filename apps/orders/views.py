from rest_framework.response import Response
from rest_framework.views import APIView

from apps.accounts.permissions import IsOrganizer
from .services import get_organizer_order_summary


class OrganizerOrderSummaryView(APIView):
    permission_classes = [IsOrganizer]

    def get(self, request):
        return Response(
            get_organizer_order_summary(
                organizer=request.user,
            )
        )
