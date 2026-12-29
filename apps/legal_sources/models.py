"""
legal_sources.models
─────────────────────
Database models for the verified legal knowledge base.

Design principles
-----------------
1. Original statutory text is stored verbatim in statutory_text.
   AI-generated explanations are stored separately and clearly labelled.
2. Every record carries a verification_status — PENDING_REVIEW until checked.
3. Source URL, document hash, and page references are recorded for traceability.
4. Legal text is never silently replaced with a summary.
5. Fabricated citations are never auto-accepted.

Target section counts (validation targets only — never fabricate to fill gaps):
- BNS  — Bharatiya Nyaya Sanhita, 2023:         358 sections
- BNSS — Bharatiya Nagarik Suraksha Sanhita, 2023: 531 sections
- BSA  — Bharatiya Sakshya Adhiniyam, 2023:      170 sections
- TOTAL:                                          1,059 sections
"""

from django.db import models


# ── Constants ─────────────────────────────────────────────────────────

EXPECTED_SECTION_COUNTS = {
    "BNS":  358,
    "BNSS": 531,
    "BSA":  170,
}
EXPECTED_TOTAL_SECTIONS = 1059


# ── Enumerations ──────────────────────────────────────────────────────

class ActCode(models.TextChoices):
    BNS   = "BNS",   "Bharatiya Nyaya Sanhita, 2023"
    BNSS  = "BNSS",  "Bharatiya Nagarik Suraksha Sanhita, 2023"
    BSA   = "BSA",   "Bharatiya Sakshya Adhiniyam, 2023"
    OTHER = "OTHER", "Other"


class VerificationStatus(models.TextChoices):
    PENDING_REVIEW = "PENDING_REVIEW", "Pending Review"
    EXTRACTED      = "EXTRACTED",      "Extracted (not yet reviewed)"
    HUMAN_REVIEWED = "HUMAN_REVIEWED", "Human Reviewed"
    UNVERIFIED     = "UNVERIFIED",     "Unverified / Source Unavailable"
    SUPERSEDED     = "SUPERSEDED",     "Superseded by Amendment"


class HindiStatus(models.TextChoices):
    """State of the official Hindi text of a section (see docs/HINDI_DATA.md)."""
    VERIFIED     = "verified",     "Verified (passed automated checks)"
    NEEDS_REVIEW = "needs_review", "Needs review (failed a check, text not stored)"
    MISSING      = "missing",      "Missing (no Hindi block found)"
    UNMATCHED    = "unmatched",    "Unmatched (block could not be assigned)"


class HindiExtractionMethod(models.TextChoices):
    TEXT      = "text",      "PDF text layer"
    OCR       = "ocr",       "Tesseract OCR (hin)"
    CONVERTER = "converter", "Legacy-font converter"


class JudgmentVerificationStatus(models.TextChoices):
    UNVERIFIED       = "UNVERIFIED",       "Unverified"
    SOURCE_CONFIRMED = "SOURCE_CONFIRMED", "Source URL Confirmed"
    HUMAN_REVIEWED   = "HUMAN_REVIEWED",   "Human Reviewed"
    DISPUTED         = "DISPUTED",         "Disputed / Possibly Incorrect"


# ── Act ───────────────────────────────────────────────────────────────

class Act(models.Model):
    """Top-level legislation record (BNS / BNSS / BSA)."""

    code = models.CharField(max_length=10, choices=ActCode.choices, unique=True)
    full_name = models.CharField(max_length=300)
    year = models.PositiveSmallIntegerField()
    description = models.TextField(blank=True)

    # Completeness target — validation use only, never fabricate to fill
    expected_section_count = models.PositiveIntegerField(
        default=0,
        help_text="Target section count per official Act. Validation use only.",
    )

    # Commencement
    commencement_date = models.DateField(null=True, blank=True)
    commencement_notification = models.CharField(max_length=300, blank=True)

    # Source provenance
    source_url = models.URLField(max_length=500, blank=True)
    source_document_name = models.CharField(max_length=300, blank=True)
    document_hash = models.CharField(
        max_length=64, blank=True,
        help_text="SHA-256 of the official source PDF.",
    )
    access_date = models.DateField(null=True, blank=True)
    document_version = models.CharField(max_length=100, blank=True)
    dataset_version = models.CharField(max_length=20, default="1.0.0")

    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["code"]
        verbose_name = "act"
        verbose_name_plural = "acts"

    def __str__(self) -> str:
        return f"{self.code} — {self.full_name} ({self.year})"

    def extracted_section_count(self) -> int:
        return self.sections.count()

    def completeness_gap(self) -> int:
        if not self.expected_section_count:
            return 0
        return self.expected_section_count - self.extracted_section_count()


# ── Chapter ───────────────────────────────────────────────────────────

class Chapter(models.Model):
    """A chapter within an Act (e.g. Chapter I — Preliminary)."""

    act = models.ForeignKey(Act, on_delete=models.CASCADE, related_name="chapters")
    chapter_number = models.CharField(
        max_length=20,
        help_text="Chapter number as published, e.g. 'I', 'XV'.",
    )
    chapter_heading = models.CharField(max_length=500)
    first_section = models.CharField(max_length=30, blank=True)
    last_section = models.CharField(max_length=30, blank=True)
    source_pages = models.JSONField(default=list)
    verification_status = models.CharField(
        max_length=20,
        choices=VerificationStatus.choices,
        default=VerificationStatus.PENDING_REVIEW,
    )
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["act", "chapter_number"]
        unique_together = [("act", "chapter_number")]
        verbose_name = "chapter"
        verbose_name_plural = "chapters"

    def __str__(self) -> str:
        return f"{self.act.code} Chapter {self.chapter_number} — {self.chapter_heading[:60]}"


# ── Section ───────────────────────────────────────────────────────────

class Section(models.Model):
    """
    A single section of an Act.

    statutory_text is always verbatim from the official source.
    plain_explanation is AI-generated and explicitly labelled as such.
    """

    act = models.ForeignKey(Act, on_delete=models.CASCADE, related_name="sections")
    chapter = models.ForeignKey(
        Chapter, on_delete=models.SET_NULL, null=True, blank=True,
        related_name="sections",
    )
    section_number = models.CharField(
        max_length=30,
        help_text="Section number exactly as in the Act, e.g. '303', '115'.",
    )
    heading = models.CharField(max_length=500, blank=True)

    # Verbatim statutory text — NEVER replace with AI summary
    statutory_text = models.TextField()

    # AI-generated explanation — always labelled
    plain_explanation = models.TextField(
        blank=True,
        help_text="AI-GENERATED. NOT the statutory text. Always labelled as such.",
    )
    explanation_generated_by = models.CharField(max_length=100, blank=True)

    # Legal structure
    ingredients = models.JSONField(default=list)
    exceptions = models.JSONField(default=list)
    punishment = models.TextField(blank=True)
    bailable = models.BooleanField(null=True)
    cognizable = models.BooleanField(null=True)

    # Cross-references
    related_sections = models.ManyToManyField("self", blank=True, symmetrical=True)
    replaces_ipc_section = models.CharField(max_length=100, blank=True)

    # Source provenance
    source_url = models.URLField(max_length=500, blank=True)
    access_date = models.DateField(null=True, blank=True)
    page_start = models.PositiveIntegerField(null=True, blank=True)
    page_end = models.PositiveIntegerField(null=True, blank=True)
    source_document_hash = models.CharField(max_length=64, blank=True)
    dataset_version = models.CharField(max_length=20, default="1.0.0")

    # Verification
    verification_status = models.CharField(
        max_length=20,
        choices=VerificationStatus.choices,
        default=VerificationStatus.PENDING_REVIEW,
    )
    verified_by = models.CharField(max_length=200, blank=True)
    verified_at = models.DateTimeField(null=True, blank=True)

    # Index state
    indexed = models.BooleanField(default=False)

    # Official Hindi text (display and retrieval aid; English stays authoritative).
    # Written only by `manage.py import_hindi_sections`; empty unless verified.
    title_hi = models.CharField(max_length=500, blank=True, default="")
    text_hi = models.TextField(blank=True, default="")
    hindi_status = models.CharField(
        max_length=20, choices=HindiStatus.choices, default=HindiStatus.MISSING,
    )
    hindi_reason = models.CharField(max_length=60, blank=True, default="")
    hindi_source = models.CharField(max_length=300, blank=True, default="")
    hindi_extraction_method = models.CharField(
        max_length=12, choices=HindiExtractionMethod.choices, blank=True, default="",
    )
    hindi_ocr_confidence = models.FloatField(null=True, blank=True)
    hindi_content_hash = models.CharField(max_length=64, blank=True, default="")
    hindi_imported_at = models.DateTimeField(null=True, blank=True)

    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["act", "section_number"]
        unique_together = [("act", "section_number")]
        verbose_name = "section"
        verbose_name_plural = "sections"
        indexes = [
            models.Index(fields=["act", "verification_status"]),
            models.Index(fields=["indexed"]),
            models.Index(fields=["act", "section_number"]),
            models.Index(fields=["act", "hindi_status"]),
        ]

    def __str__(self) -> str:
        return f"{self.act.code} s.{self.section_number} — {self.heading[:60]}"

    @property
    def full_reference(self) -> str:
        return f"Section {self.section_number}, {self.act.full_name} ({self.act.year})"

    @property
    def is_authoritative(self) -> bool:
        return self.verification_status == VerificationStatus.HUMAN_REVIEWED

    @property
    def hindi_display_ok(self) -> bool:
        """The single gate for showing or indexing Hindi text."""
        return self.hindi_status == HindiStatus.VERIFIED and bool(self.text_hi)

    def retrieval_text(self) -> str:
        parts = []
        if self.heading:
            parts.append(f"Section {self.section_number}: {self.heading}")
        parts.append(self.statutory_text)
        if self.punishment:
            parts.append(f"Punishment: {self.punishment}")
        return "\n".join(parts)


# ── Subsection ────────────────────────────────────────────────────────

class Subsection(models.Model):
    """
    A subsection, clause, proviso, or explanation within a Section.
    Preserves hierarchy: Section → Subsection → Clause.
    """

    SUBSECTION_TYPES = [
        ("SUBSECTION",  "Subsection"),
        ("CLAUSE",      "Clause"),
        ("PROVISO",     "Proviso"),
        ("EXPLANATION", "Explanation"),
        ("EXCEPTION",   "Exception"),
        ("OTHER",       "Other"),
    ]

    section = models.ForeignKey(Section, on_delete=models.CASCADE, related_name="subsections")
    subsection_number = models.CharField(
        max_length=20,
        help_text="As in the Act, e.g. '(1)', '(a)', 'Explanation 1'.",
    )
    subsection_type = models.CharField(max_length=20, choices=SUBSECTION_TYPES, default="SUBSECTION")
    exact_text = models.TextField()
    clauses = models.JSONField(default=list)
    provisos = models.JSONField(default=list)
    explanations = models.JSONField(default=list)
    source_page_start = models.PositiveIntegerField(null=True, blank=True)
    source_page_end = models.PositiveIntegerField(null=True, blank=True)
    order_index = models.PositiveSmallIntegerField(default=0)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["section", "order_index"]
        unique_together = [("section", "subsection_number")]
        verbose_name = "subsection"
        verbose_name_plural = "subsections"

    def __str__(self) -> str:
        return f"{self.section} {self.subsection_number}"


# ── RetrievalChunk ────────────────────────────────────────────────────

class RetrievalChunk(models.Model):
    """
    A retrieval-optimised chunk derived from a Section.
    Never changes original statutory wording.
    Never combines unrelated sections.
    """

    section = models.ForeignKey(Section, on_delete=models.CASCADE, related_name="chunks")
    subsection = models.ForeignKey(
        Subsection, on_delete=models.SET_NULL, null=True, blank=True,
        related_name="chunks",
    )
    chunk_index = models.PositiveSmallIntegerField(default=0)
    chunk_text = models.TextField()
    act_code = models.CharField(max_length=10)
    section_number = models.CharField(max_length=30)
    subsection_reference = models.CharField(max_length=20, blank=True)
    source_page_start = models.PositiveIntegerField(null=True, blank=True)
    source_page_end = models.PositiveIntegerField(null=True, blank=True)
    embedding_model = models.CharField(max_length=100, blank=True)
    dataset_version = models.CharField(max_length=20, default="1.0.0")
    verification_status = models.CharField(
        max_length=20,
        choices=VerificationStatus.choices,
        default=VerificationStatus.PENDING_REVIEW,
    )
    indexed = models.BooleanField(default=False)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["section", "chunk_index"]
        unique_together = [("section", "chunk_index")]
        verbose_name = "retrieval chunk"
        verbose_name_plural = "retrieval chunks"

    def __str__(self) -> str:
        return f"{self.act_code} s.{self.section_number} chunk[{self.chunk_index}]"


# ── Amendment ─────────────────────────────────────────────────────────

class Amendment(models.Model):
    section = models.ForeignKey(Section, on_delete=models.CASCADE, related_name="amendments")
    description = models.TextField()
    amended_text = models.TextField(blank=True)
    effective_date = models.DateField(null=True, blank=True)
    notification_no = models.CharField(max_length=300, blank=True)
    source_url = models.URLField(max_length=500, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["section", "effective_date"]
        verbose_name = "amendment"
        verbose_name_plural = "amendments"

    def __str__(self) -> str:
        return f"Amendment to {self.section} (effective {self.effective_date})"


# ── DatasetVersion ────────────────────────────────────────────────────

class DatasetVersion(models.Model):
    """
    Records each dataset version for reproducibility.
    Historical versions are never overwritten.
    """

    act = models.ForeignKey(Act, on_delete=models.CASCADE, related_name="versions")
    version_number = models.CharField(max_length=20)
    source_document_name = models.CharField(max_length=300, blank=True)
    source_document_hash = models.CharField(max_length=64, blank=True)
    source_url = models.URLField(max_length=500, blank=True)
    ingestion_date = models.DateField(auto_now_add=True)
    expected_sections = models.PositiveIntegerField(default=0)
    extracted_sections = models.PositiveIntegerField(default=0)
    validation_status = models.CharField(
        max_length=20,
        choices=VerificationStatus.choices,
        default=VerificationStatus.PENDING_REVIEW,
    )
    validation_report = models.JSONField(default=dict)
    change_summary = models.TextField(blank=True)
    is_active = models.BooleanField(
        default=False,
        help_text="True for the currently active version. Requires human approval.",
    )
    activated_by = models.CharField(max_length=200, blank=True)
    activated_at = models.DateTimeField(null=True, blank=True)
    notes = models.TextField(blank=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["act", "-version_number"]
        unique_together = [("act", "version_number")]
        verbose_name = "dataset version"
        verbose_name_plural = "dataset versions"

    def __str__(self) -> str:
        active = "active" if self.is_active else "inactive"
        return f"{self.act.code} v{self.version_number} ({active})"


# ── Judgment ──────────────────────────────────────────────────────────

class Judgment(models.Model):
    court = models.CharField(max_length=300)
    case_title = models.CharField(max_length=500)
    citation = models.CharField(max_length=300, blank=True)
    judgment_date = models.DateField(null=True, blank=True)
    relevant_passage = models.TextField()
    legal_proposition = models.TextField(blank=True)
    procedural_context = models.TextField(blank=True)
    related_sections = models.ManyToManyField(Section, blank=True)
    source_url = models.URLField(max_length=500, blank=True)
    access_date = models.DateField(null=True, blank=True)
    verification_status = models.CharField(
        max_length=20,
        choices=JudgmentVerificationStatus.choices,
        default=JudgmentVerificationStatus.UNVERIFIED,
    )
    precedential_note = models.TextField(blank=True)
    indexed = models.BooleanField(default=False)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["-judgment_date", "court"]
        verbose_name = "judgment"
        verbose_name_plural = "judgments"

    def __str__(self) -> str:
        return f"{self.case_title} ({self.court}, {self.judgment_date})"

    def retrieval_text(self) -> str:
        parts = [f"{self.case_title}, {self.court}"]
        if self.citation:
            parts.append(f"Citation: {self.citation}")
        parts.append(self.relevant_passage)
        return "\n".join(parts)
