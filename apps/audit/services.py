from .models import AuditLog


def _get_request_ip_address(request):
    forwarded_for = request.META.get("HTTP_X_FORWARDED_FOR", "")

    if forwarded_for:
        return forwarded_for.split(",")[0].strip()

    return request.META.get("REMOTE_ADDR")


def record_audit_log(
    *,
    actor=None,
    action,
    target=None,
    target_type="",
    target_id="",
    metadata=None,
    request=None,
):
    if target is not None:
        target_type = (
            f"{target._meta.app_label}.{target.__class__.__name__}"
        )
        target_id = str(target.pk)

    request_method = ""
    request_path = ""
    ip_address = None
    user_agent = ""

    if request is not None:
        request_method = request.method
        request_path = request.path
        ip_address = _get_request_ip_address(request)
        user_agent = request.META.get("HTTP_USER_AGENT", "")

    return AuditLog.objects.create(
        actor=actor,
        action=action,
        target_type=target_type,
        target_id=target_id,
        metadata=metadata or {},
        request_method=request_method,
        request_path=request_path,
        ip_address=ip_address,
        user_agent=user_agent,
    )
