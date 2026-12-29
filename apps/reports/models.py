"""
reports.models
───────────────
Decision-support report models for BNS-JDSS.

Design principles
-----------------
1. The report is labelled as AI-generated decision support at every
   level — it is NOT a judicial order or legal advice.
2. Reports are versioned and append-only. Reviewer edits create new
   versions; originals are never overwritten.
3. Each of the 18 required sections is stored as a separate ReportSection
   row so reviewers can accept/edit individual sections independently.
4. The actual judicial decision (if any) is stored in a separate field,
   completely isolated from the AI report content.
5. Only an authorised reviewer may record the actual judicial outcome.
6. Audit history is maintained via the AuditEvent app (Phase 7); here
   we store the minimum needed to trace every version.
"""

import uuid
from django.conf import settings
from django.db import models

from apps.cases.models import Case
from apps.analysis.models import CaseAnalysis


# ── Enumerations ───────────────────────────────────────────────────────

class ReportStatus(models.TextChoices):
    DRAFT      = "DRAFT",      "Draft (AI-generated, not yet reviewed)"
    REVIEWED   = "REVIEWED",   "Under Review"
    FINALISED  = "FINALISED",  "Finalised by Reviewer"
    SUPERSEDED = "SUPERSEDED", "Superseded by newer version"


class SectionStatus(models.TextChoices):
    PENDING  = "PENDING",  "Pending Review"
    ACCEPTED = "ACCEPTED", "Accepted by Reviewer"
    EDITED   = "EDITED",   "Edited by Reviewer"
    REJECTED = "REJECTED", "Rejected by Reviewer"


# Section numbers matching the 18 required sections from the spec
SECTION_NUMBERS = [
    (1,  "Case Metadata and Procedural Stage"),
    (2,  "Documents Reviewed"),
    (3,  "Case Chronology"),
    (4,  "Relevant Statutory Provisions"),
    (5,  "Issues Requiring Determination"),
    (6,  "Prosecution Arguments"),
    (7,  "Defence Arguments"),
    (8,  "Evidence Analysis"),
    (9,  "Contradictions and Limitations"),
    (10, "Witness-Related Issues"),
    (11, "Relevant Precedents and Legal Authorities"),
    (12, "Procedural Questions"),
    (13, "Missing Information and Unresolved Matters"),
    (14, "Alternative Interpretations"),
    (15, "Suggested Questions for Human Review"),
    (16, "Source and Version References"),
    (17, "AI Limitations and Uncertainty"),
    (18, "Human Reviewer Comments and Changes"),
]


# ── DecisionSupportReport ──────────────────────────────────────────────

class DecisionSupportReport(models.Model):
    """
    A versioned AI-generated decision-support report for a case.

    IMPORTANT LABELS (must appear in every rendered output):
    - "AI-GENERATED DECISION SUPPORT — NOT A JUDICIAL ORDER"
    - "This report requires review by a qualified legal professional."
    - "The AI does not determine guilt, innocence, or admissibility."

    The `judicial_decision` field is COMPLETELY SEPARATE from the AI
    report. Only a REVIEWER or ADMIN may populate it, and it records
    the actual court decision (if known) — never the AI's assessment.
    """

    id              = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    case            = models.ForeignKey(Case, on_delete=models.CASCADE,
                                        related_name="reports")
    analysis        = models.ForeignKey(CaseAnalysis, on_delete=models.SET_NULL,
                                        null=True, blank=True,
                                        related_name="reports",
                                        help_text="The CaseAnalysis this report is based on.")
    version         = models.PositiveIntegerField(default=1)
    stage_at_report = models.CharField(max_length=30, blank=True,
                                       help_text="Case stage when report was generated.")
    status          = models.CharField(max_length=15, choices=ReportStatus.choices,
                                       default=ReportStatus.DRAFT)

    # Top-level AI content (all labelled)
    report_title    = models.CharField(max_length=500, blank=True)
    ai_disclaimer   = models.TextField(
        default=(
            "AI-GENERATED DECISION SUPPORT — NOT A JUDICIAL ORDER. "
            "This report was produced by BNS-JDSS, an educational research prototype. "
            "It requires review by a qualified legal professional before any reliance "
            "is placed on its contents. The AI does not determine guilt, innocence, "
            "admissibility of evidence, or the credibility of witnesses."
        ),
        help_text="Mandatory disclaimer shown at the top of every report.",
    )

    # Judicial decision — SEPARATE from AI content; reviewer-only
    judicial_decision = models.TextField(
        blank=True,
        help_text=(
            "ACTUAL JUDICIAL DECISION — entered by authorised reviewer only. "
            "This field is COMPLETELY SEPARATE from the AI-generated report. "
            "It records what the court actually decided, not what the AI assessed."
        ),
    )
    judicial_decision_recorded_by = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.SET_NULL,
        null=True, blank=True,
        related_name="decisions_recorded",
    )
    judicial_decision_recorded_at = models.DateTimeField(null=True, blank=True)

    # Provenance
    generated_by    = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.SET_NULL,
        null=True, related_name="reports_generated",
    )
    generated_at    = models.DateTimeField(auto_now_add=True)
    reviewed_by     = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.SET_NULL,
        null=True, blank=True,
        related_name="reports_reviewed",
    )
    reviewed_at     = models.DateTimeField(null=True, blank=True)

    # Versioning
    supersedes      = models.ForeignKey(
        "self", null=True, blank=True, on_delete=models.SET_NULL,
        related_name="superseded_by",
    )

    class Meta:
        ordering        = ["case", "-version"]
        unique_together = [("case", "version")]
        verbose_name    = "decision-support report"
        verbose_name_plural = "decision-support reports"

    def __str__(self) -> str:
        return (
            f"Report v{self.version} — {self.case.case_number} "
            f"[{self.get_status_display()}]"
        )

    @classmethod
    def next_version(cls, case) -> int:
        last = cls.objects.filter(case=case).order_by("-version").first()
        return (last.version + 1) if last else 1

    @property
    def is_editable(self) -> bool:
        return self.status in (ReportStatus.DRAFT, ReportStatus.REVIEWED)


# ── ReportSection ──────────────────────────────────────────────────────

class ReportSection(models.Model):
    """
    A single numbered section of a DecisionSupportReport.

    The `original_content` stores the AI-generated text as first produced
    and is NEVER modified after creation.

    The `reviewed_content` stores the reviewer's edited version (if any).
    Downstream rendering always uses reviewed_content if it exists,
    otherwise original_content.

    source_refs mirrors the format from AnalysisFinding — each ref is:
    { type, id, passage, url, verified }
    """

    id               = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    report           = models.ForeignKey(DecisionSupportReport, on_delete=models.CASCADE,
                                         related_name="sections")
    section_number   = models.PositiveSmallIntegerField(
        help_text="Section number 1–18."
    )
    section_title    = models.CharField(max_length=200)

    # AI-generated content — immutable after creation
    original_content = models.TextField(
        help_text="AI-generated content. Never modified after creation.",
    )

    # Reviewer-edited content (optional)
    reviewed_content = models.TextField(
        blank=True,
        help_text=(
            "Reviewer's edited version of this section. "
            "Empty means the original AI content is used."
        ),
    )

    # Source traceability
    source_refs      = models.JSONField(
        default=list,
        help_text="Source references for claims in this section.",
    )

    # Review state
    status           = models.CharField(max_length=10, choices=SectionStatus.choices,
                                         default=SectionStatus.PENDING)
    reviewer_note    = models.TextField(blank=True)
    reviewed_by      = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.SET_NULL,
        null=True, blank=True,
        related_name="sections_reviewed",
    )
    reviewed_at      = models.DateTimeField(null=True, blank=True)

    created_at       = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering        = ["report", "section_number"]
        unique_together = [("report", "section_number")]
        verbose_name    = "report section"
        verbose_name_plural = "report sections"

    def __str__(self) -> str:
        return f"§{self.section_number} {self.section_title} — Report v{self.report.version}"

    @property
    def active_content(self) -> str:
        """Return reviewed content if available, else original AI content."""
        return self.reviewed_content if self.reviewed_content.strip() else self.original_content
