"""
cases.models
─────────────
Core case management models for BNS-JDSS.

Design notes:
- Case uses a UUID primary key to prevent enumeration.
- All stage transitions are recorded as ProceduralEvents, not just the
  current stage field, so the timeline is always available.
- DisputedIssue is versioned: closing one creates a new version rather
  than updating in place, preserving history.
"""

import uuid

from django.conf import settings
from django.db import models


# ── Choice enumerations ────────────────────────────────────────────────

class CaseCategory(models.TextChoices):
    COGNIZABLE = "COGNIZABLE", "Cognizable Offence"
    NON_COGNIZABLE = "NON_COGNIZABLE", "Non-Cognizable Offence"
    BAILABLE = "BAILABLE", "Bailable Offence"
    NON_BAILABLE = "NON_BAILABLE", "Non-Bailable Offence"
    SESSIONS = "SESSIONS", "Sessions Trial"
    MAGISTRATE = "MAGISTRATE", "Magistrate Trial"
    SUMMARY = "SUMMARY", "Summary Trial"
    OTHER = "OTHER", "Other"


class CaseStage(models.TextChoices):
    FIR_REGISTERED = "FIR_REGISTERED", "FIR Registered"
    INVESTIGATION = "INVESTIGATION", "Under Investigation"
    CHARGE_SHEET_FILED = "CHARGE_SHEET_FILED", "Charge Sheet Filed"
    COGNIZANCE = "COGNIZANCE", "Cognizance Taken"
    BAIL_HEARING = "BAIL_HEARING", "Bail Hearing"
    CHARGE_FRAMING = "CHARGE_FRAMING", "Charge Framing"
    TRIAL = "TRIAL", "Trial"
    ARGUMENTS = "ARGUMENTS", "Final Arguments"
    JUDGMENT = "JUDGMENT", "Judgment"
    APPEAL = "APPEAL", "Appeal"
    CLOSED = "CLOSED", "Closed"
    OTHER = "OTHER", "Other"


class PartyRole(models.TextChoices):
    ACCUSED = "ACCUSED", "Accused"
    COMPLAINANT = "COMPLAINANT", "Complainant"
    VICTIM = "VICTIM", "Victim"
    STATE = "STATE", "State (Prosecution)"
    WITNESS = "WITNESS", "Witness"
    INTERVENER = "INTERVENER", "Intervener / Amicus"
    OTHER = "OTHER", "Other"


class IssueStatus(models.TextChoices):
    OPEN = "OPEN", "Open / Disputed"
    RESOLVED = "RESOLVED", "Resolved"
    ADMITTED = "ADMITTED", "Admitted by Both Parties"
    WITHDRAWN = "WITHDRAWN", "Withdrawn"


class IssueType(models.TextChoices):
    FACTUAL = "FACTUAL", "Factual Issue"
    LEGAL = "LEGAL", "Legal Issue"
    PROCEDURAL = "PROCEDURAL", "Procedural Issue"
    EVIDENCE = "EVIDENCE", "Evidence Issue"
    MIXED = "MIXED", "Mixed Fact and Law"


# ── Models ─────────────────────────────────────────────────────────────

class Case(models.Model):
    """
    Central record for a criminal case.
    """

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    case_number = models.CharField(
        max_length=100,
        unique=True,
        help_text="Official case/FIR number, or a generated reference.",
    )
    title = models.CharField(
        max_length=500,
        help_text="Short descriptive title, e.g. 'State vs. Rajesh Sharma'.",
    )
    category = models.CharField(
        max_length=30,
        choices=CaseCategory.choices,
        default=CaseCategory.OTHER,
    )
    stage = models.CharField(
        max_length=30,
        choices=CaseStage.choices,
        default=CaseStage.FIR_REGISTERED,
    )

    # Jurisdiction and court
    court_name = models.CharField(max_length=255, blank=True)
    jurisdiction_district = models.CharField(max_length=100, blank=True)
    jurisdiction_state = models.CharField(max_length=100, blank=True)

    # Incident details
    incident_date = models.DateField(null=True, blank=True)
    incident_location = models.CharField(max_length=500, blank=True)
    incident_summary = models.TextField(
        blank=True,
        help_text="Brief factual summary of the alleged incident.",
    )

    # Legal version context
    applicable_acts = models.JSONField(
        default=list,
        help_text="List of applicable act codes, e.g. ['BNS', 'BNSS', 'BSA'].",
    )
    legal_version_note = models.TextField(
        blank=True,
        help_text="Notes on which version/amendment of the law applies.",
    )

    # Audit fields
    created_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True,
        related_name="cases_created",
    )
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    # Counsel assigned to the case (e.g. defence advocates). They can see the
    # case and file documents and submissions in it. Added by the case
    # creator or an admin.
    counsel = models.ManyToManyField(
        settings.AUTH_USER_MODEL, blank=True, related_name="cases_as_counsel",
    )

    # Research / demo flag
    is_synthetic = models.BooleanField(
        default=False,
        help_text="True for synthetic/demo cases used in development and testing.",
    )

    class Meta:
        ordering = ["-created_at"]
        verbose_name = "case"
        verbose_name_plural = "cases"

    def __str__(self) -> str:
        return f"[{self.case_number}] {self.title}"


class CaseParty(models.Model):
    """
    A person or entity involved in the case (accused, complainant, victim, state …).
    """

    case = models.ForeignKey(Case, on_delete=models.CASCADE, related_name="parties")
    role = models.CharField(max_length=30, choices=PartyRole.choices)
    name = models.CharField(max_length=255)
    alias = models.CharField(max_length=255, blank=True, help_text="Also known as.")
    age = models.PositiveSmallIntegerField(null=True, blank=True)
    address = models.TextField(blank=True)
    identification = models.CharField(
        max_length=255,
        blank=True,
        help_text="ID document type and number (optional).",
    )
    # Legal representative (lawyer / public prosecutor)
    representative_name = models.CharField(max_length=255, blank=True)
    representative_bar_no = models.CharField(max_length=100, blank=True)

    notes = models.TextField(blank=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["role", "name"]
        verbose_name = "case party"
        verbose_name_plural = "case parties"

    def __str__(self) -> str:
        return f"{self.get_role_display()}: {self.name} ({self.case.case_number})"


class ProceduralEvent(models.Model):
    """
    A dated event in the case timeline (hearing, order, FIR registration, etc.).
    These are recorded by authorised users, not auto-generated by the AI.
    """

    case = models.ForeignKey(Case, on_delete=models.CASCADE, related_name="events")
    event_date = models.DateField()
    event_type = models.CharField(
        max_length=100,
        help_text="E.g. 'FIR Filed', 'Bail Application', 'Charge Framed'.",
    )
    description = models.TextField()
    stage_after = models.CharField(
        max_length=30,
        choices=CaseStage.choices,
        blank=True,
        help_text="Case stage following this event, if it changed.",
    )
    recorded_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True,
        related_name="events_recorded",
    )
    source_document = models.CharField(
        max_length=255,
        blank=True,
        help_text="Reference to the order, document, or record that records this event.",
    )
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["event_date", "created_at"]
        verbose_name = "procedural event"
        verbose_name_plural = "procedural events"

    def __str__(self) -> str:
        return f"{self.event_date} – {self.event_type} ({self.case.case_number})"


class DisputedIssue(models.Model):
    """
    A factual or legal issue that is contested between the parties.

    Issues are versioned: when an issue is resolved or a new version is needed,
    close the current issue (status != OPEN) and create a new row linked via
    the 'supersedes' field.  Historical versions are never deleted.
    """

    case = models.ForeignKey(Case, on_delete=models.CASCADE, related_name="disputed_issues")
    issue_type = models.CharField(max_length=20, choices=IssueType.choices)
    description = models.TextField(help_text="Clear statement of the issue.")
    status = models.CharField(
        max_length=20, choices=IssueStatus.choices, default=IssueStatus.OPEN
    )
    prosecution_position = models.TextField(blank=True)
    defence_position = models.TextField(blank=True)
    resolution_note = models.TextField(
        blank=True,
        help_text="How the issue was resolved; only for RESOLVED/ADMITTED/WITHDRAWN.",
    )
    # Versioning
    version = models.PositiveSmallIntegerField(default=1)
    supersedes = models.ForeignKey(
        "self",
        null=True,
        blank=True,
        on_delete=models.SET_NULL,
        related_name="superseded_by",
        help_text="Previous version of this issue, if any.",
    )
    # AI-generated flag
    ai_identified = models.BooleanField(
        default=False,
        help_text="True if first identified by the AI analysis (requires human review).",
    )
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["case", "issue_type", "version"]
        verbose_name = "disputed issue"
        verbose_name_plural = "disputed issues"

    def __str__(self) -> str:
        return (
            f"[{self.get_issue_type_display()}] {self.description[:60]}… "
            f"(v{self.version}, {self.status})"
        )


class CaseEmbedding(models.Model):
    """
    Cached embedding of a case's facts, used by the Similar Case Finder.

    The vector is the L2-normalised float32 output of the same encoder the
    section search uses (``ai.embeddings.encoder.get_encoder``). ``source_hash``
    is a SHA-256 of the model name and the source text; when the text changes
    (for example new claims arrive) the hash differs and the vector is recomputed.
    """
    case = models.OneToOneField(Case, on_delete=models.CASCADE, related_name="embedding")
    vector = models.BinaryField(help_text="float32 bytes of the normalised embedding.")
    dim = models.PositiveIntegerField()
    model_name = models.CharField(max_length=200, blank=True)
    source_hash = models.CharField(max_length=64)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        verbose_name = "case embedding"
        verbose_name_plural = "case embeddings"

    def __str__(self) -> str:
        return f"Embedding of {self.case_id} ({self.dim}d, {self.source_hash[:8]})"
