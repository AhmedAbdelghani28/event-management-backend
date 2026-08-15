from .services import record_audit_log


class AuditLogMiddleware:
    WRITE_METHODS = {"POST", "PUT", "PATCH", "DELETE"}
    SKIPPED_PATHS = {
        "/api/payments/paymob/webhook/",
    }

    def __init__(self, get_response):
        self.get_response = get_response

    def __call__(self, request):
        response = self.get_response(request)

        if self._should_log_request(request):
            actor = request.user if request.user.is_authenticated else None
            record_audit_log(
                actor=actor,
                action=f"api.{request.method.lower()}",
                metadata={
                    "status_code": response.status_code,
                },
                request=request,
            )

        return response

    def _should_log_request(self, request):
        return (
            request.path.startswith("/api/")
            and request.method in self.WRITE_METHODS
            and request.path not in self.SKIPPED_PATHS
        )
