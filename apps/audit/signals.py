"""
audit.signals
──────────────
Django signal handlers that automatically create AuditEvent rows
when key models are created, updated, or deleted.

Wired up in AuditConfig.ready() — no manual registration needed.

Tracked models (Phase 7):
  - Case, CaseParty, ProceduralEvent, DisputedIssue
  - CaseDocument, DocumentPage
  - EvidenceItem, ChainOfCustodyEvent
  - Witness, WitnessStatement, StatementInconsistency
  - Submission, Claim, LegalCitation, ContradictionFlag
  - CaseAnalysis, AnalysisFinding
  - DecisionSupportReport, ReportSection
  - ReviewSession, ReviewFinding

The actor (user) is determined via thread-local storage set by a
middleware that captures request.user on every HTTP request.
For non-HTTP actions (management commands, scripts), actor is null.

Diff strategy for UPDATE:
  Only fields that actually changed are included in the diff dict.
  Sensitive fields (password hashes, tokens) are never stored.
"""

import logging
from threading import local

from django.db.models.signals import post_save, post_delete, pre_save
from django.dispatch import receiver

logger = logging.getLogger(__name__)

# ── Thread-local actor storage ─────────────────────────────────────────

_thread_locals = local()

def set_current_user(user):
    """Called by middleware to store the current request user."""
    _thread_locals.user = user

def get_current_user():
    """Return the current user or None for non-HTTP contexts."""
    return getattr(_thread_locals, "user", None)

def clear_current_user():
    """Called at end of request to avoid leaking between threads."""
    if hasattr(_thread_locals, "user"):
        del _thread_locals.user


# ── Models to track ───────────────────────────────────────────────────

_TRACKED_APPS = [
    "apps.cases",
    "apps.documents",
    "apps.evidence",
    "apps.witnesses",
    "apps.submissions",
    "apps.analysis",
    "apps.reports",
    "apps.reviews",
    "apps.legal_sources",
]

# Fields that should NEVER be stored in audit diffs
_SENSITIVE_FIELDS = {
    "password", "hash", "token", "secret", "api_key",
    "sha256_hash",  # we log this separately on upload, not in every update
}


def _is_tracked(sender):
    """Return True if sender's app label is in our tracked list."""
    app_label = getattr(sender._meta, "app_label", "")
    return any(app_label == app.replace("apps.", "") for app in _TRACKED_APPS)


def _safe_diff(instance, old_values=None):
    """Build a diff dict of changed fields. For CREATE, returns current values."""
    if old_values is None:
        # CREATE — store key fields
        result = {}
        for f in instance._meta.fields:
            if f.name in _SENSITIVE_FIELDS:
                continue
            val = getattr(instance, f.attname, None)
            if val is not None:
                result[f.name] = str(val)[:500]
        return result

    # UPDATE — only include changed fields
    result = {}
    for f in instance._meta.fields:
        if f.name in _SENSITIVE_FIELDS:
            continue
        old_val = old_values.get(f.name)
        new_val = getattr(instance, f.attname, None)
        if str(old_val) != str(new_val):
            result[f.name] = {
                "old": str(old_val)[:500] if old_val is not None else None,
                "new": str(new_val)[:500] if new_val is not None else None,
            }
    return result


def _capture_old_values(instance):
    """Store current field values on the instance before save for diff."""
    old = {}
    if instance.pk:
        try:
            existing = type(instance).objects.filter(pk=instance.pk).first()
            if existing:
                for f in instance._meta.fields:
                    old[f.name] = getattr(existing, f.attname, None)
        except Exception:
            pass
    return old


# ── Pre-save: capture old values for diff ──────────────────────────────

@receiver(pre_save)
def audit_pre_save(sender, instance, **kwargs):
    """Capture old field values before the save, store on the instance."""
    if not _is_tracked(sender):
        return
    if sender.__name__ == "AuditEvent":
        return
    if sender._meta.app_label in ("admin", "auth", "contenttypes", "sessions"):
        return
    # Store old values on the instance so post_save can diff
    instance._audit_old_values = _capture_old_values(instance)


# ── Signal receivers ──────────────────────────────────────────────────

@receiver(post_save)
def audit_on_save(sender, instance, created, **kwargs):
    """Log CREATE and UPDATE events for tracked models."""
    if not _is_tracked(sender):
        return

    # Skip AuditEvent itself (would be recursive)
    if sender.__name__ == "AuditEvent":
        return

    # Skip Django internal models
    if sender._meta.app_label in ("admin", "auth", "contenttypes", "sessions"):
        return

    try:
        from .models import AuditEvent, AuditAction

        action = AuditAction.CREATE if created else AuditAction.UPDATE

        if action == AuditAction.UPDATE:
            old_values = getattr(instance, "_audit_old_values", {})
            diff = _safe_diff(instance, old_values)
            # For UPDATE with no actual changes, skip
            if not diff:
                return
        else:
            diff = _safe_diff(instance)

        AuditEvent.objects.create(
            table_name  = sender._meta.db_table,
            object_id   = str(instance.pk),
            object_repr = str(instance)[:500],
            action      = action,
            actor       = get_current_user(),
            diff        = diff,
        )
    except Exception as exc:
        # Audit failures must never crash the application
        logger.warning("Audit signal failed for %s pk=%s: %s", sender.__name__, instance.pk, exc)


@receiver(post_delete)
def audit_on_delete(sender, instance, **kwargs):
    """Log DELETE events for tracked models."""
    if not _is_tracked(sender):
        return
    if sender.__name__ == "AuditEvent":
        return
    if sender._meta.app_label in ("admin", "auth", "contenttypes", "sessions"):
        return

    try:
        from .models import AuditEvent, AuditAction

        AuditEvent.objects.create(
            table_name  = sender._meta.db_table,
            object_id   = str(instance.pk),
            object_repr = str(instance)[:500],
            action      = AuditAction.DELETE,
            actor       = get_current_user(),
            diff        = {"deleted": True},
        )
    except Exception as exc:
        logger.warning("Audit delete signal failed for %s pk=%s: %s", sender.__name__, instance.pk, exc)
