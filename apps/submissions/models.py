"""
submissions.models
───────────────────
Petition and sequential argument analysis models for BNS-JDSS.

Design principles
-----------------
1. Every submission is stored with its original document and metadata.
   Nothing is silently discarded.
2. Claims are extracted by the AI and flagged as AI-extracted=True.
   A human reviewer may correct them.
3. Legal citations extracted by the AI are always verified against the
   legal knowledge base before being used in analysis.  Unverified
   citations are labelled UNVERIFIED and must not be treated as
   authoritative sources.
4. Allegations remain allegations unless changed by a recorded court
   finding (ProceduralEvent).  The system never upgrades the status of
   a claim to "proved" on its own.
5. Both parties receive symmetrical analysis — the same extraction and
   comparison depth is applied to prosecution and defence submissions.
6. New versions of disputed issues are created rather than editing
   existing rows, preserving history.
7. Contradiction flags are AI-generated and require human review.
"""

import uuid
from django.conf import settings
from django.db import models

from apps.cases.models import Case, CaseStage, DisputedIssue


class CurrentManager(models.Manager):
    """Default manager for Claim and LegalCitation: rows replaced by a
    forced re-extraction (superseded_at set) are left out."""

    def get_queryset(self):
        return super().get_queryset().filter(superseded_at__isnull=True)


# ── Enumerations ───────────────────────────────────────────────────────

class SubmissionParty(models.TextChoices):
    PROSECUTION  = "PROSECUTION",  "Prosecution"
    DEFENCE      = "DEFENCE",      "Defence"
    COURT        = "COURT",        "Court (suo motu)"
    AMICUS       = "AMICUS",       "Amicus Curiae"
    OTHER        = "OTHER",        "Other"


class SubmissionType(models.TextChoices):
    PETITION          = "PETITION",          "Petition"
    WRITTEN_SUBMISSION= "WRITTEN_SUBMISSION", "Written Submission"
    ARGUMENT          = "ARGUMENT",          "Oral Argument (Recorded)"
    REPLY             = "REPLY",             "Reply / Rejoinder"
    BAIL_APPLICATION  = "BAIL_APPLICATION",  "Bail Application"
    CHARGE_SHEET      = "CHARGE_SHEET",      "Charge Sheet"
    COMPLAINT         = "COMPLAINT",         "Complaint"
    COUNTER_AFFIDAVIT = "COUNTER_AFFIDAVIT", "Counter Affidavit"
    OTHER             = "OTHER",             "Other"


class ClaimType(models.TextChoices):
    FACTUAL          = "FACTUAL",          "Factual Allegation"
    LEGAL_ARGUMENT   = "LEGAL_ARGUMENT",   "Legal Argument"
    RELIEF_SOUGHT    = "RELIEF_SOUGHT",    "Relief Sought"
    EVIDENCE_RELIANCE= "EVIDENCE_RELIANCE","Reliance on Evidence"
    WITNESS_REFERENCE= "WITNESS_REFERENCE","Reference to Witness"
    PROCEDURAL       = "PROCEDURAL",       "Procedural Point"
    OTHER            = "OTHER",            "Other"


class CitationVerificationStatus(models.TextChoices):
    UNVERIFIED      = "UNVERIFIED",       "Unverified — not checked against KB"
    VERIFIED_EXISTS = "VERIFIED_EXISTS",  "Verified — section exists in knowledge base"
    VERIFIED_MATCH  = "VERIFIED_MATCH",   "Verified — text matches knowledge base"
    MISMATCH        = "MISMATCH",         "Mismatch — text differs from knowledge base"
    NOT_FOUND       = "NOT_FOUND",        "Not Found in knowledge base"
    HALLUCINATED    = "HALLUCINATED",     "Flagged as Hallucinated / Fabricated"


class ContradictionSeverity(models.TextChoices):
    LOW    = "LOW",    "Low — minor or likely immaterial"
    MEDIUM = "MEDIUM", "Medium — potentially relevant"
    HIGH   = "HIGH",   "High — significant factual contradiction"


class ContradictionStatus(models.TextChoices):
    OPEN     = "OPEN",     "Open — awaiting human review"
    RESOLVED = "RESOLVED", "Resolved by human reviewer"
    DISMISSED= "DISMISSED","Dismissed — not materially inconsistent"


# ── Submission ─────────────────────────────────────────────────────────

class Submission(models.Model):
    """
    A single petition, written submission, or argument filed by a party.

    The `version` field allows tracking superseded submissions —
    when an amended petition is filed, a new Submission is created with
    version n+1 and `supersedes` pointing to the previous one.
    """

    id              = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    case            = models.ForeignKey(Case, on_delete=models.CASCADE, related_name="submissions")

    # Identity
    party           = models.CharField(max_length=20, choices=SubmissionParty.choices)
    submission_type = models.CharField(max_length=25, choices=SubmissionType.choices)
    title           = models.CharField(max_length=500, blank=True,
                                       help_text="Short descriptive title.")
    filed_date      = models.DateField(null=True, blank=True)
    stage           = models.CharField(max_length=30, choices=CaseStage.choices, blank=True,
                                       help_text="Case stage at time of filing.")

    # Linked document
    document        = models.ForeignKey(
        "documents.CaseDocument",
        on_delete=models.SET_NULL,
        null=True, blank=True,
        related_name="submissions",
    )

    # Free-text summary (human or AI — labelled separately)
    summary         = models.TextField(blank=True, help_text="Human-written summary.")
    ai_summary      = models.TextField(
        blank=True,
        help_text="AI-GENERATED summary. NOT a court finding.",
    )

    # Versioning
    version         = models.PositiveSmallIntegerField(default=1)
    supersedes      = models.ForeignKey(
        "self", null=True, blank=True, on_delete=models.SET_NULL,
        related_name="superseded_by",
    )

    # Extraction state
    extraction_done     = models.BooleanField(default=False)
    # Language of the text that was analysed ("en" or "hi") and a warning shown
    # next to the claims when they were extracted from Hindi (unverified).
    input_language      = models.CharField(max_length=5, blank=True, default="")
    extraction_warning  = models.TextField(blank=True, default="")
    extraction_model    = models.CharField(max_length=100, blank=True)
    extraction_done_at  = models.DateTimeField(null=True, blank=True)

    # Audit
    filed_by        = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.SET_NULL,
        null=True, related_name="submissions_filed",
    )
    created_at      = models.DateTimeField(auto_now_add=True)
    updated_at      = models.DateTimeField(auto_now=True)

    class Meta:
        ordering        = ["case", "filed_date", "party"]
        verbose_name    = "submission"
        verbose_name_plural = "submissions"

    def __str__(self) -> str:
        return (
            f"[{self.get_party_display()}] {self.get_submission_type_display()} "
            f"v{self.version} — {self.case.case_number}"
        )


# ── Claim ──────────────────────────────────────────────────────────────

class Claim(models.Model):
    """
    A discrete claim, allegation, or argument extracted from a submission.

    Claims extracted by the AI have `ai_extracted=True` and require
    human review.  An allegation is NEVER automatically upgraded to a
    proved fact — `is_allegation` remains True until a court finding
    (recorded as a ProceduralEvent) changes it.
    """

    id              = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    submission      = models.ForeignKey(Submission, on_delete=models.CASCADE,
                                        related_name="claims")
    claim_type      = models.CharField(max_length=25, choices=ClaimType.choices)

    # The claim text — always from the source document
    claim_text      = models.TextField(
        help_text="The claim as stated in the submission. "
                  "Do not paraphrase without labelling.",
    )
    source_passage  = models.TextField(
        blank=True,
        help_text="Exact passage from the source document that supports this claim.",
    )
    page_reference  = models.CharField(max_length=50, blank=True,
                                        help_text="Page(s) in source document.")

    # Legal arguments and evidence references
    legal_arguments = models.TextField(blank=True)
    evidence_refs   = models.JSONField(default=list,
                                       help_text="List of EvidenceItem IDs referenced.")
    witness_refs    = models.JSONField(default=list,
                                       help_text="List of Witness IDs referenced.")

    # Status flags — NEVER auto-set by AI
    is_allegation   = models.BooleanField(
        default=True,
        help_text=(
            "True while this remains an unproved allegation. "
            "Only a recorded court finding may set this False."
        ),
    )
    is_disputed     = models.BooleanField(default=True)

    # AI extraction metadata
    ai_extracted    = models.BooleanField(
        default=False,
        help_text="True if this claim was extracted by the AI (requires human review).",
    )
    # Hindi input: claim_text and source_passage stay in the original language;
    # claim_text_en is an AI gloss (unverified). span_verified is True when the
    # Hindi passage was found verbatim in the submission text.
    language        = models.CharField(max_length=5, blank=True, default="en")
    claim_text_en   = models.TextField(blank=True, default="")
    span_verified   = models.BooleanField(null=True, blank=True)
    ai_confidence   = models.FloatField(
        null=True, blank=True,
        help_text="Extraction confidence score (0–1), if available.",
    )
    human_verified  = models.BooleanField(default=False)

    # Set when a forced re-extraction replaces this claim. The row is kept
    # (contradiction flags and reviewer records may point at it) but the
    # default manager hides it.
    superseded_at   = models.DateTimeField(null=True, blank=True, db_index=True)

    # Linked disputed issue
    disputed_issue  = models.ForeignKey(
        DisputedIssue, on_delete=models.SET_NULL,
        null=True, blank=True, related_name="claims",
    )

    created_at      = models.DateTimeField(auto_now_add=True)
    updated_at      = models.DateTimeField(auto_now=True)

    objects     = CurrentManager()   # hides superseded rows
    all_objects = models.Manager()   # includes them

    class Meta:
        base_manager_name = "all_objects"
        ordering     = ["submission", "claim_type"]
        verbose_name = "claim"
        verbose_name_plural = "claims"

    def __str__(self) -> str:
        allegation_tag = "[ALLEGATION]" if self.is_allegation else "[FINDING]"
        return f"{allegation_tag} {self.claim_text[:80]}… ({self.submission})"


# ── LegalCitation ──────────────────────────────────────────────────────

class LegalCitation(models.Model):
    """
    A legal citation extracted from a submission or claim.

    CRITICAL: Citations are NEVER used as authoritative sources until
    verified against the legal knowledge base.  Unverified citations
    from the LLM are treated as potentially hallucinated until confirmed.
    """

    id              = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    submission      = models.ForeignKey(Submission, on_delete=models.CASCADE,
                                        related_name="citations")
    claim           = models.ForeignKey(Claim, on_delete=models.SET_NULL,
                                        null=True, blank=True, related_name="citations")

    # As extracted from the submission text
    act_code        = models.CharField(max_length=10, blank=True,
                                        help_text="e.g. 'BNS', 'BNSS', 'BSA'.")
    section_number  = models.CharField(max_length=30, blank=True)
    verbatim_text   = models.TextField(
        blank=True,
        help_text="Exact text of the citation as it appears in the submission.",
    )
    cited_for       = models.TextField(
        blank=True,
        help_text="What legal proposition this citation is cited for.",
    )

    # Verification against knowledge base
    verification_status = models.CharField(
        max_length=20,
        choices=CitationVerificationStatus.choices,
        default=CitationVerificationStatus.UNVERIFIED,
    )
    # Link to verified Section in the knowledge base (if found)
    verified_section = models.ForeignKey(
        "legal_sources.Section",
        on_delete=models.SET_NULL,
        null=True, blank=True,
        related_name="citation_references",
    )
    mismatch_note   = models.TextField(
        blank=True,
        help_text="Explanation of mismatch or hallucination if verification_status is MISMATCH or HALLUCINATED.",
    )

    ai_extracted    = models.BooleanField(default=False)
    superseded_at   = models.DateTimeField(null=True, blank=True, db_index=True)
    created_at      = models.DateTimeField(auto_now_add=True)

    objects     = CurrentManager()
    all_objects = models.Manager()

    class Meta:
        base_manager_name = "all_objects"
        ordering     = ["submission", "act_code", "section_number"]
        verbose_name = "legal citation"
        verbose_name_plural = "legal citations"

    def __str__(self) -> str:
        return (
            f"{self.act_code} s.{self.section_number} "
            f"[{self.get_verification_status_display()}] — {self.submission}"
        )


# ── ContradictionFlag ──────────────────────────────────────────────────

class ContradictionFlag(models.Model):
    """
    An AI-flagged contradiction between two claims from different submissions.

    This is NOT a court finding.  The AI identifies passages that appear
    to contradict each other and flags them for human review.  A human
    reviewer must assess whether the contradiction is material.

    Both parties are treated symmetrically — contradictions are flagged
    regardless of which party filed which submission.
    """

    id              = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    case            = models.ForeignKey(Case, on_delete=models.CASCADE,
                                        related_name="contradiction_flags")
    claim_a         = models.ForeignKey(Claim, on_delete=models.CASCADE,
                                        related_name="contradictions_as_a")
    claim_b         = models.ForeignKey(Claim, on_delete=models.CASCADE,
                                        related_name="contradictions_as_b")

    # The conflicting passages
    passage_a       = models.TextField()
    passage_b       = models.TextField()

    # AI explanation — always labelled
    ai_explanation  = models.TextField(
        help_text=(
            "AI-GENERATED explanation of the apparent contradiction. "
            "This is NOT a finding of fact. "
            "A human reviewer must determine materiality."
        ),
    )
    ai_model        = models.CharField(max_length=100, blank=True)
    severity        = models.CharField(
        max_length=10, choices=ContradictionSeverity.choices, default=ContradictionSeverity.MEDIUM
    )
    detected_at     = models.DateTimeField(auto_now_add=True)

    # Human resolution
    status          = models.CharField(
        max_length=15, choices=ContradictionStatus.choices, default=ContradictionStatus.OPEN
    )
    resolution_note = models.TextField(blank=True)
    resolved_by     = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.SET_NULL,
        null=True, blank=True, related_name="contradictions_resolved",
    )
    resolved_at     = models.DateTimeField(null=True, blank=True)

    class Meta:
        ordering     = ["case", "-detected_at"]
        verbose_name = "contradiction flag"
        verbose_name_plural = "contradiction flags"

    def __str__(self) -> str:
        return (
            f"Contradiction [{self.severity}]: "
            f"{self.claim_a.submission.get_party_display()} vs "
            f"{self.claim_b.submission.get_party_display()} — {self.case.case_number}"
        )
