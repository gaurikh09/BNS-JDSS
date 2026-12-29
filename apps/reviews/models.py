"""
reviews.models
──────────────
Formalised review session and per-finding review records for BNS-JDSS.

Design principles
-----------------
1. The original AI output is ALWAYS preserved separately from reviewer
   changes.  ReviewFinding.original_text stores what the AI produced;
   ReviewFinding.revised_text stores what the reviewer changed it to.
2. Every review action records who, when, and why (reason field).
3. Review sessions are append-only.  A new session creates a new row;
   existing sessions are never edited.
4. The system does NOT automatically retrain the model on every reviewer
   action.  Reviewed feedback is used for evaluation and error analysis
   first, then may inform future training decisions.
5. Hallucination flags are tracked distinctly from accept/reject so
   error patterns can be analysed separately.
"""

import uuid
from django.conf import settings
from django.db import models

from apps.analysis.models import CaseAnalysis, AnalysisFinding
from apps.reports.models import DecisionSupportReport


# ── Enumerations ───────────────────────────────────────────────────────

class ReviewAction(models.TextChoices):
    ACCEPT              = "ACCEPT",              "Accept Finding"
    REJECT              = "REJECT",              "Reject Finding"
    EDIT                = "EDIT",                "Edit Finding"
    FLAG_HALLUCINATION  = "FLAG_HALLUCINATION",  "Flag as Hallucination"
    MARK_UNCERTAIN      = "MARK_UNCERTAIN",      "Mark as Uncertain"
    RESTORE             = "RESTORE",             "Restore Original"


class SessionStatus(models.TextChoices):
    IN_PROGRESS = "IN_PROGRESS", "In Progress"
    COMPLETED   = "COMPLETED",   "Completed"
    ABANDONED   = "ABANDONED",   "Abandoned"


# ── ReviewSession ──────────────────────────────────────────────────────

class ReviewSession(models.Model):
    """
    A single review session by an authorised reviewer.

    A session groups together all review actions taken on a specific
    analysis or report during one sitting.  Multiple sessions may exist
    for the same analysis (e.g. initial review, then a re-review after
    corrections).
    """

    id              = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    case            = models.ForeignKey(
        "cases.Case", on_delete=models.CASCADE, related_name="review_sessions"
    )
    analysis        = models.ForeignKey(
        CaseAnalysis, on_delete=models.SET_NULL, null=True, blank=True,
        related_name="review_sessions",
    )
    report          = models.ForeignKey(
        DecisionSupportReport, on_delete=models.SET_NULL, null=True, blank=True,
        related_name="review_sessions",
    )
    reviewer        = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.CASCADE,
        related_name="review_sessions",
    )
    status          = models.CharField(
        max_length=15, choices=SessionStatus.choices,
        default=SessionStatus.IN_PROGRESS,
    )
    overall_comment = models.TextField(
        blank=True,
        help_text="Reviewer's overall comment on the analysis/report at end of session.",
    )
    started_at      = models.DateTimeField(auto_now_add=True)
    completed_at    = models.DateTimeField(null=True, blank=True)

    class Meta:
        ordering        = ["-started_at"]
        verbose_name    = "review session"
        verbose_name_plural = "review sessions"

    def __str__(self) -> str:
        return (
            f"Review Session by {self.reviewer} — "
            f"{self.case.case_number} ({self.get_status_display()})"
        )

    @property
    def finding_count(self) -> int:
        return self.findings.count()

    @property
    def accepted_count(self) -> int:
        return self.findings.filter(action=ReviewAction.ACCEPT).count()

    @property
    def rejected_count(self) -> int:
        return self.findings.filter(action=ReviewAction.REJECT).count()

    @property
    def hallucination_count(self) -> int:
        return self.findings.filter(action=ReviewAction.FLAG_HALLUCINATION).count()


# ── ReviewFinding ──────────────────────────────────────────────────────

class ReviewFinding(models.Model):
    """
    A single reviewer action on one AI finding or report section.

    Stores the ORIGINAL text (as produced by the AI) and the REVISED text
    (if the reviewer edited it).  This separation is critical for audit:
    the original AI output can never be lost or overwritten.
    """

    id              = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    session         = models.ForeignKey(
        ReviewSession, on_delete=models.CASCADE, related_name="findings"
    )

    # Link to the finding or section being reviewed
    analysis_finding = models.ForeignKey(
        AnalysisFinding, on_delete=models.CASCADE, null=True, blank=True,
        related_name="review_findings",
    )
    report_section  = models.ForeignKey(
        "reports.ReportSection", on_delete=models.CASCADE, null=True, blank=True,
        related_name="review_findings",
    )

    # The action taken
    action          = models.CharField(max_length=25, choices=ReviewAction.choices)

    # Original AI output — preserved, never modified
    original_text   = models.TextField(
        blank=True,
        help_text="The AI's original text at the time of review. Never modified.",
    )

    # Reviewer's revised text (if EDIT action)
    revised_text    = models.TextField(
        blank=True,
        help_text="The reviewer's corrected version (if edited). Empty for non-edit actions.",
    )

    # Why the reviewer took this action
    reason          = models.TextField(
        blank=True,
        help_text="Reviewer's explanation for this action.",
    )

    # Reviewer metadata
    reviewed_by     = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.SET_NULL, null=True,
        related_name="review_actions",
    )
    reviewed_at     = models.DateTimeField(auto_now_add=True)

    # For tracking — does NOT trigger model retraining
    used_for_training = models.BooleanField(
        default=False,
        help_text=(
            "Set to True ONLY when the reviewed feedback is explicitly approved "
            "for inclusion in a future training dataset. Default is False — "
            "feedback is used for evaluation and error analysis first."
        ),
    )

    class Meta:
        ordering        = ["-reviewed_at"]
        verbose_name    = "review finding"
        verbose_name_plural = "review findings"

    def __str__(self) -> str:
        target = self.analysis_finding or self.report_section
        return (
            f"[{self.get_action_display()}] {target} "
            f"by {self.reviewed_by} at {self.reviewed_at:%Y-%m-%d %H:%M}"
        )
