"""
witnesses.models
─────────────────
Witness profile and testimony history for BNS-JDSS.

Design principles
-----------------
1. The system must NOT automatically label a witness truthful, dishonest,
   or credible based on writing style, confidence, or emotion.
2. AI observations are stored separately from actual court findings and
   are always labelled as AI-generated.
3. Credibility and reliability determinations belong exclusively to the
   appropriate human decision-maker.
4. Statement versions are append-only — earlier versions are never deleted.
5. Inconsistency records flag differences for human review; they do not
   constitute findings.
6. Confidentiality flags restrict who can view identifying information.
"""

import uuid
from django.conf import settings
from django.db import models
from apps.cases.models import Case


# ── Enumerations ──────────────────────────────────────────────────────

class WitnessRole(models.TextChoices):
    EYEWITNESS          = "EYEWITNESS",         "Eyewitness"
    EXPERT              = "EXPERT",             "Expert Witness"
    CHARACTER           = "CHARACTER",          "Character Witness"
    INVESTIGATING_OFFICER = "INVESTIGATING_OFFICER", "Investigating Officer"
    MEDICAL             = "MEDICAL",            "Medical Professional"
    FORENSIC            = "FORENSIC",           "Forensic Expert"
    OFFICIAL            = "OFFICIAL",           "Official / Government Witness"
    OTHER               = "OTHER",              "Other"


class WitnessPartyAlignment(models.TextChoices):
    PROSECUTION = "PROSECUTION", "Prosecution Witness"
    DEFENCE     = "DEFENCE",     "Defence Witness"
    COURT       = "COURT",       "Court Witness"
    COMMON      = "COMMON",      "Common to Both Parties"
    UNDETERMINED = "UNDETERMINED", "Not Yet Determined"


class ExaminationType(models.TextChoices):
    EXAMINATION_IN_CHIEF = "EXAMINATION_IN_CHIEF", "Examination-in-Chief"
    CROSS_EXAMINATION    = "CROSS_EXAMINATION",    "Cross-Examination"
    RE_EXAMINATION       = "RE_EXAMINATION",       "Re-Examination"
    WRITTEN_STATEMENT    = "WRITTEN_STATEMENT",    "Written Statement"
    SECTION_161          = "SECTION_161",          "Section 161 BNSS Statement (Police)"
    SECTION_164          = "SECTION_164",          "Section 164 BNSS Statement (Magistrate)"
    OTHER                = "OTHER",                "Other"


class InconsistencyResolution(models.TextChoices):
    UNRESOLVED       = "UNRESOLVED",       "Unresolved — Awaiting Human Review"
    EXPLAINED        = "EXPLAINED",        "Explained / Reconciled by Court"
    MATERIAL         = "MATERIAL",         "Found Material by Court"
    IMMATERIAL       = "IMMATERIAL",       "Found Immaterial by Court"
    WITHDRAWN        = "WITHDRAWN",        "Withdrawn / Corrected by Witness"


# ── Witness ────────────────────────────────────────────────────────────

class Witness(models.Model):
    """
    Profile of a witness in a criminal case.

    `name` and `contact_info` may be hidden from non-privileged users
    when `is_protected` is True (e.g. protected witness schemes).
    """

    id              = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    case            = models.ForeignKey(Case, on_delete=models.CASCADE, related_name="witnesses")

    # Identity — access-controlled when is_protected=True
    name            = models.CharField(max_length=300)
    alias           = models.CharField(max_length=200, blank=True, help_text="Court-assigned alias if identity is protected.")
    age             = models.PositiveSmallIntegerField(null=True, blank=True)
    address         = models.TextField(blank=True)
    contact_info    = models.TextField(blank=True, help_text="Kept confidential unless is_protected=False.")
    occupation      = models.CharField(max_length=300, blank=True)

    # Role and alignment
    role            = models.CharField(max_length=30, choices=WitnessRole.choices, default=WitnessRole.OTHER)
    party_alignment = models.CharField(max_length=20, choices=WitnessPartyAlignment.choices, default=WitnessPartyAlignment.UNDETERMINED)
    relationship_to_case = models.TextField(blank=True, help_text="How the witness is connected to the case or parties.")

    # Source documents that introduced this witness
    source_document_refs = models.JSONField(default=list, help_text="List of CaseDocument IDs that reference this witness.")

    # Access control
    is_protected    = models.BooleanField(default=False, help_text="If True, identifying details are restricted.")
    protection_order_ref = models.CharField(max_length=300, blank=True, help_text="Court order granting protection, if any.")

    # Audit
    registered_by   = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.SET_NULL, null=True, related_name="witnesses_registered")
    created_at      = models.DateTimeField(auto_now_add=True)
    updated_at      = models.DateTimeField(auto_now=True)

    class Meta:
        ordering        = ["case", "name"]
        verbose_name    = "witness"
        verbose_name_plural = "witnesses"

    def __str__(self) -> str:
        display = self.alias if self.is_protected and self.alias else self.name
        return f"{display} [{self.get_role_display()}] — {self.case.case_number}"

    def display_name(self, requesting_user=None) -> str:
        """Return alias for protected witnesses unless requester has reviewer/admin role."""
        if not self.is_protected:
            return self.name
        if requesting_user and requesting_user.role in ("ADMIN", "REVIEWER"):
            return self.name
        return self.alias or f"Protected Witness ({self.id.hex[:8]})"


# ── WitnessStatement ───────────────────────────────────────────────────

class WitnessStatement(models.Model):
    """
    A versioned statement from a witness.

    Multiple versions are stored (e.g. police statement, magistrate
    statement, examination-in-chief, cross-examination).  Versions are
    never deleted — each is a separate row.
    """

    id              = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    witness         = models.ForeignKey(Witness, on_delete=models.CASCADE, related_name="statements")

    examination_type = models.CharField(max_length=25, choices=ExaminationType.choices)
    version_number   = models.PositiveSmallIntegerField(
        default=1,
        help_text="Statement version within this examination type. Starts at 1.",
    )

    # Statement content
    statement_text   = models.TextField(help_text="Full text of the statement as recorded.")
    summary          = models.TextField(blank=True, help_text="Human-written summary (optional).")

    # AI observations — clearly labelled, NOT credibility findings
    ai_observations  = models.TextField(
        blank=True,
        help_text=(
            "AI-GENERATED observations about themes, topics, or potential areas "
            "requiring clarification. This is NOT a credibility or reliability finding. "
            "Credibility determinations are exclusively for the appropriate human decision-maker."
        ),
    )
    ai_observations_model = models.CharField(max_length=100, blank=True)

    # Provenance
    statement_date   = models.DateField(null=True, blank=True)
    recorded_by      = models.CharField(max_length=300, blank=True, help_text="Name of officer, magistrate, or counsel who recorded it.")
    source_document  = models.ForeignKey(
        "documents.CaseDocument",
        on_delete=models.SET_NULL,
        null=True, blank=True,
        related_name="witness_statements",
    )
    page_references  = models.CharField(max_length=200, blank=True, help_text="Page numbers in source document, e.g. '12-15'.")

    # Actual court findings (human-entered only)
    court_finding    = models.TextField(
        blank=True,
        help_text=(
            "Actual finding of the court regarding this statement, if any. "
            "Must be entered by an authorised reviewer — never auto-generated."
        ),
    )

    # Metadata
    entered_by       = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.SET_NULL, null=True, related_name="statements_entered")
    created_at       = models.DateTimeField(auto_now_add=True)
    updated_at       = models.DateTimeField(auto_now=True)

    class Meta:
        ordering        = ["witness", "examination_type", "version_number"]
        unique_together = [("witness", "examination_type", "version_number")]
        verbose_name    = "witness statement"
        verbose_name_plural = "witness statements"

    def __str__(self) -> str:
        return (
            f"{self.witness} — {self.get_examination_type_display()} "
            f"v{self.version_number} ({self.statement_date})"
        )


# ── StatementInconsistency ─────────────────────────────────────────────

class StatementInconsistency(models.Model):
    """
    A recorded inconsistency between two witness statements.

    The AI identifies differences and explains why they may matter.
    It does NOT determine whether the inconsistency is material,
    or whether the witness is truthful.  That determination belongs
    exclusively to the appropriate human decision-maker.

    Inconsistencies are flagged for human review — the resolution field
    is only populated by an authorised reviewer.
    """

    id           = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    witness      = models.ForeignKey(Witness, on_delete=models.CASCADE, related_name="inconsistencies")
    statement_a  = models.ForeignKey(WitnessStatement, on_delete=models.CASCADE, related_name="inconsistencies_as_a")
    statement_b  = models.ForeignKey(WitnessStatement, on_delete=models.CASCADE, related_name="inconsistencies_as_b")

    # Exact passages that differ
    passage_a    = models.TextField(help_text="Exact passage from statement_a that appears inconsistent.")
    passage_b    = models.TextField(help_text="Exact passage from statement_b that appears inconsistent.")

    # AI-generated explanation — always labelled
    ai_explanation = models.TextField(
        help_text=(
            "AI-GENERATED explanation of why these passages may be inconsistent "
            "and why the difference may be legally relevant. "
            "This is NOT a finding of fact and must not be treated as such."
        ),
    )
    ai_model       = models.CharField(max_length=100, blank=True)
    detected_at    = models.DateTimeField(auto_now_add=True)

    # Severity hint (AI-assigned, not binding)
    SEVERITY_CHOICES = [
        ("LOW",    "Low — Minor or likely immaterial difference"),
        ("MEDIUM", "Medium — Potentially relevant difference"),
        ("HIGH",   "High — Significant factual contradiction"),
    ]
    severity_hint   = models.CharField(max_length=10, choices=SEVERITY_CHOICES, default="MEDIUM")

    # Human resolution — only an authorised reviewer may set this
    resolution      = models.CharField(
        max_length=20,
        choices=InconsistencyResolution.choices,
        default=InconsistencyResolution.UNRESOLVED,
    )
    resolution_note = models.TextField(
        blank=True,
        help_text="Human reviewer's explanation of how the inconsistency was resolved.",
    )
    resolved_by     = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True, blank=True,
        related_name="inconsistencies_resolved",
    )
    resolved_at     = models.DateTimeField(null=True, blank=True)

    class Meta:
        ordering     = ["witness", "-detected_at"]
        verbose_name = "statement inconsistency"
        verbose_name_plural = "statement inconsistencies"

    def __str__(self) -> str:
        return (
            f"Inconsistency: {self.witness} — "
            f"{self.statement_a.get_examination_type_display()} v{self.statement_a.version_number} "
            f"vs {self.statement_b.get_examination_type_display()} v{self.statement_b.version_number}"
        )
