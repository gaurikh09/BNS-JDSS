"""
analysis.models
────────────────
Versioned AI analysis records for BNS-JDSS.

Design principles
-----------------
1. Every analysis is append-only. Existing rows are never edited;
   new submissions produce new CaseAnalysis versions.
2. Every AnalysisFinding carries source_refs — a JSON list of
   { type, id, passage, url, verified } objects so every claim
   the AI makes traces to a document passage or legal provision.
3. The analysis never declares guilt, innocence, or admissibility.
4. Finding types distinguish agreed facts, disputed facts, evidence
   links, legal ingredients, exceptions, procedural questions,
   missing information, counterarguments, and uncertainty.
5. Both parties' submissions receive equal retrieval depth — the
   snapshot includes prosecution AND defence claims.
6. The model version, embedding model, and retrieval source list
   are recorded so the provenance of every analysis is auditable.
"""

import uuid
from django.conf import settings
from django.db import models

from apps.cases.models import Case


# ── Enumerations ───────────────────────────────────────────────────────

class AnalysisTrigger(models.TextChoices):
    NEW_SUBMISSION  = "NEW_SUBMISSION",  "New Submission Filed"
    NEW_EVIDENCE    = "NEW_EVIDENCE",    "New Evidence Registered"
    MANUAL          = "MANUAL",          "Manual Request"
    STAGE_CHANGE    = "STAGE_CHANGE",    "Case Stage Change"
    REANALYSIS      = "REANALYSIS",      "Re-analysis Requested"


class FindingType(models.TextChoices):
    AGREED_FACT      = "AGREED_FACT",      "Agreed Fact"
    DISPUTED_FACT    = "DISPUTED_FACT",    "Disputed Fact"
    EVIDENCE_LINK    = "EVIDENCE_LINK",    "Evidence Link"
    LEGAL_INGREDIENT = "LEGAL_INGREDIENT", "Applicable Legal Ingredient"
    EXCEPTION        = "EXCEPTION",        "Statutory Exception / Proviso"
    PROCEDURAL_Q     = "PROCEDURAL_Q",     "Procedural Question"
    MISSING_INFO     = "MISSING_INFO",     "Missing Information"
    COUNTERARGUMENT  = "COUNTERARGUMENT",  "Counterargument"
    UNCERTAINTY      = "UNCERTAINTY",      "AI Uncertainty / Limitation"
    LEGAL_AUTHORITY  = "LEGAL_AUTHORITY",  "Relevant Legal Authority"


class AnalysisStatus(models.TextChoices):
    PENDING   = "PENDING",   "Pending"
    RUNNING   = "RUNNING",   "Running"
    COMPLETED = "COMPLETED", "Completed"
    FAILED    = "FAILED",    "Failed"


# ── CaseAnalysis ───────────────────────────────────────────────────────

class CaseAnalysis(models.Model):
    """
    A single versioned AI analysis of a case at a specific point in time.

    Multiple analyses may exist for the same case. Each new submission
    or evidence item triggers a new version rather than overwriting the
    previous one.
    """

    id              = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    case            = models.ForeignKey(Case, on_delete=models.CASCADE,
                                        related_name="analyses")
    version         = models.PositiveIntegerField(default=1)
    trigger         = models.CharField(max_length=25, choices=AnalysisTrigger.choices,
                                       default=AnalysisTrigger.MANUAL)
    trigger_ref     = models.CharField(
        max_length=100, blank=True,
        help_text="ID of the submission, evidence item, or event that triggered this analysis.",
    )
    stage_at_analysis = models.CharField(
        max_length=30, blank=True,
        help_text="Case stage when this analysis was run.",
    )
    status          = models.CharField(max_length=15, choices=AnalysisStatus.choices,
                                       default=AnalysisStatus.PENDING)

    # Provenance — recorded for every analysis so output is fully auditable
    llm_model       = models.CharField(max_length=100, blank=True)
    embedding_model = models.CharField(max_length=100, blank=True)
    template_version = models.CharField(max_length=20, blank=True)

    # Retrieval statistics
    retrieval_sources = models.JSONField(
        default=list,
        help_text=(
            "List of retrieved legal section IDs and scores used in this analysis. "
            "Each entry: {section_id, act_code, section_number, score, verified}."
        ),
    )
    retrieval_query   = models.TextField(blank=True)
    sections_retrieved = models.PositiveIntegerField(default=0)

    # Case snapshot — what the model was given (stored for audit)
    case_snapshot   = models.JSONField(
        default=dict,
        help_text=(
            "Snapshot of the case state at the time of analysis: parties, stage, "
            "prosecution claims, defence claims, evidence summary, disputed issues. "
            "Never modified after creation."
        ),
    )

    # Top-level AI output
    executive_summary = models.TextField(
        blank=True,
        help_text="AI-GENERATED executive summary of the analysis. NOT a court finding.",
    )
    key_questions     = models.JSONField(
        default=list,
        help_text="Questions flagged for the human reviewer.",
    )
    missing_information = models.TextField(
        blank=True,
        help_text="Information the AI could not find or determine reliably.",
    )
    uncertainty_statement = models.TextField(
        blank=True,
        help_text="Mandatory: AI's statement of its own limitations for this analysis.",
    )

    # Error capture
    error_message   = models.TextField(blank=True)

    # Timing
    started_at      = models.DateTimeField(null=True, blank=True)
    completed_at    = models.DateTimeField(null=True, blank=True)
    created_by      = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.SET_NULL,
        null=True, related_name="analyses_created",
    )
    created_at      = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering        = ["case", "-version"]
        unique_together = [("case", "version")]
        verbose_name    = "case analysis"
        verbose_name_plural = "case analyses"

    def __str__(self) -> str:
        return (
            f"Analysis v{self.version} — {self.case.case_number} "
            f"[{self.get_status_display()}]"
        )

    @classmethod
    def next_version(cls, case) -> int:
        last = cls.objects.filter(case=case).order_by("-version").first()
        return (last.version + 1) if last else 1


# ── AnalysisFinding ────────────────────────────────────────────────────

class AnalysisFinding(models.Model):
    """
    A single structured finding within a CaseAnalysis.

    Every finding must carry source_refs so downstream code can verify
    that every AI claim traces to a document passage or legal provision.

    source_refs schema (list of dicts):
    [
      {
        "type":     "section" | "document" | "claim" | "evidence" | "judgment",
        "id":       <int or uuid str>,
        "passage":  "<exact quoted text>",
        "url":      "<source URL>",
        "verified": <bool>   // False if AI-generated; True if from verified KB
      }
    ]
    """

    id              = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    analysis        = models.ForeignKey(CaseAnalysis, on_delete=models.CASCADE,
                                        related_name="findings")
    finding_type    = models.CharField(max_length=25, choices=FindingType.choices)
    sequence        = models.PositiveSmallIntegerField(
        default=1,
        help_text="Display order within the analysis.",
    )

    # The finding itself
    heading         = models.CharField(max_length=500, blank=True)
    content         = models.TextField(
        help_text=(
            "AI-GENERATED finding text. For AGREED_FACT / DISPUTED_FACT this is "
            "a factual statement. For LEGAL_INGREDIENT it is a legal element. "
            "For UNCERTAINTY it declares a limitation. Never a conclusory guilt finding."
        ),
    )

    # Source traceability — mandatory for every finding
    source_refs     = models.JSONField(
        default=list,
        help_text="List of source reference dicts. See model docstring for schema.",
    )

    # Confidence (AI-assigned, 0–1)
    confidence      = models.FloatField(
        null=True, blank=True,
        help_text="AI's confidence in this finding (0.0–1.0). Not a legal determination.",
    )

    # Party attribution (for AGREED_FACT / DISPUTED_FACT)
    prosecution_position = models.TextField(blank=True)
    defence_position     = models.TextField(blank=True)

    # Human review state (set by ReviewFinding in Phase 7)
    REVIEW_CHOICES = [
        ("PENDING",             "Pending Review"),
        ("ACCEPTED",            "Accepted"),
        ("REJECTED",            "Rejected"),
        ("EDITED",              "Edited"),
        ("FLAGGED_HALLUCINATION","Flagged as Hallucination"),
        ("MARKED_UNCERTAIN",    "Marked Uncertain"),
    ]
    review_status   = models.CharField(max_length=25, choices=REVIEW_CHOICES,
                                       default="PENDING")
    reviewer_note   = models.TextField(blank=True)

    created_at      = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering     = ["analysis", "sequence"]
        verbose_name = "analysis finding"
        verbose_name_plural = "analysis findings"

    def __str__(self) -> str:
        return (
            f"[{self.get_finding_type_display()}] {self.heading[:60]} "
            f"— Analysis v{self.analysis.version}"
        )
