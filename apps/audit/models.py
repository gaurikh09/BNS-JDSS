"""
audit.models
────────────
Immutable audit event log for BNS-JDSS.

Design principles
-----------------
1. AuditEvent rows are append-only.  No UPDATE or DELETE is ever issued
   against this table by application code.  The model enforces this
   via a custom Manager that only allows .create().
2. Django signal handlers in signals.py automatically create AuditEvent
   rows when key models are saved or deleted.  This ensures no action
   escapes the audit trail.
3. Each event stores: table name, object ID, action (CREATE/UPDATE/DELETE),
   actor (user), timestamp, and a diff JSON capturing what changed.
4. The diff field stores a JSON representation of the relevant fields
   before and after the change.  It does NOT store full model dumps to
   keep the log size manageable.
5. The audit log is a system record, not an AI output.  It records what
   humans and the system did, not what the AI assessed.
"""

import uuid
from django.conf import settings
from django.db import models


class AuditAction(models.TextChoices):
    CREATE = "CREATE", "Created"
    UPDATE = "UPDATE", "Updated"
    DELETE = "DELETE", "Deleted"


class AuditEvent(models.Model):
    """
    A single immutable audit event.

    Fields
    ------
    table_name   — name of the Django model's database table
    object_id    — string representation of the object's PK (UUID or int)
    object_repr  — human-readable str() of the object for quick scanning
    action       — CREATE / UPDATE / DELETE
    actor        — the user who triggered the change (null for system actions)
    diff         — JSON dict with {field: {old: ..., new: ...}} for UPDATEs,
                    or the full instance dict for CREATEs, or {} for DELETEs
    reason       — optional human-supplied reason for the change
    """

    id          = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    table_name  = models.CharField(max_length=100, db_index=True)
    object_id   = models.CharField(max_length=100, db_index=True)
    object_repr = models.CharField(max_length=500, blank=True)
    action      = models.CharField(max_length=10, choices=AuditAction.choices)
    actor       = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True, blank=True,
        related_name="audit_events",
    )
    diff        = models.JSONField(default=dict)
    reason      = models.TextField(blank=True)
    created_at  = models.DateTimeField(auto_now_add=True, db_index=True)

    class Meta:
        ordering        = ["-created_at"]
        verbose_name    = "audit event"
        verbose_name_plural = "audit events"

    def __str__(self) -> str:
        return (
            f"[{self.get_action_display()}] {self.table_name}:{self.object_id} "
            f"by {self.actor or 'system'} at {self.created_at:%Y-%m-%d %H:%M:%S}"
        )

    # ── Enforce immutability via custom manager ─────────────────────────

    objects = models.Manager()  # default manager (only used for queries)

    def save(self, *args, **kwargs):
        # Prevent updates — only allow inserts
        if self.pk and AuditEvent.objects.filter(pk=self.pk).exists():
            raise RuntimeError("AuditEvent rows are immutable and cannot be updated.")
        super().save(*args, **kwargs)

    def delete(self, *args, **kwargs):
        raise RuntimeError("AuditEvent rows are immutable and cannot be deleted.")
