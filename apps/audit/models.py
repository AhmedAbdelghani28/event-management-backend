from django.db import models


class AuditLog(models.Model):
    actor = models.ForeignKey(
        "accounts.User",
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="audit_logs",
    )

    action = models.CharField(max_length=255)

    target_type = models.CharField(max_length=255, blank=True)
    target_id = models.CharField(max_length=255, blank=True)

    metadata = models.JSONField(default=dict, blank=True)

    request_method = models.CharField(max_length=20, blank=True)
    request_path = models.CharField(max_length=500, blank=True)
    ip_address = models.GenericIPAddressField(null=True, blank=True)
    user_agent = models.TextField(blank=True)

    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        indexes = [
            models.Index(
                fields=["actor", "created_at"],
                name="audit_actor_created_idx",
            ),
            models.Index(
                fields=["action", "created_at"],
                name="audit_action_created_idx",
            ),
            models.Index(
                fields=["target_type", "target_id"],
                name="audit_target_idx",
            ),
        ]
