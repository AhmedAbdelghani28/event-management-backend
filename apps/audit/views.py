from rest_framework.response import Response
from rest_framework.views import APIView

from apps.accounts.permissions import IsSupport
from .models import AuditLog


class AuditLogListView(APIView):
    permission_classes = [IsSupport]

    def get(self, request):
        audit_logs = (
            AuditLog.objects
            .select_related("actor")
            .order_by("-created_at", "-id")[:100]
        )

        return Response(
            {
                "results": [
                    {
                        "id": audit_log.id,
                        "actor_id": audit_log.actor_id,
                        "actor_username": (
                            audit_log.actor.username
                            if audit_log.actor
                            else ""
                        ),
                        "action": audit_log.action,
                        "target_type": audit_log.target_type,
                        "target_id": audit_log.target_id,
                        "metadata": audit_log.metadata,
                        "request_method": audit_log.request_method,
                        "request_path": audit_log.request_path,
                        "ip_address": audit_log.ip_address,
                        "created_at": audit_log.created_at,
                    }
                    for audit_log in audit_logs
                ]
            }
        )
