"""
documents.models
─────────────────
Document storage, extraction state, and correction history.

Design notes:
- Original uploaded files are NEVER modified.
- Extracted text lives in DocumentPage rows, one per page.
- Corrections create ExtractionCorrection rows; the original page text is preserved.
- SHA-256 hash of the uploaded file is recorded at upload time.
"""

import os
import uuid

from django.conf import settings
from django.db import models

from apps.cases.models import Case


def document_upload_path(instance, filename):
    """Store uploads under media/cases/<case_id>/documents/<uuid>_<filename>."""
    ext = os.path.splitext(filename)[1].lower()
    safe_name = f"{uuid.uuid4().hex}{ext}"
    return os.path.join("cases", str(instance.case.id), "documents", safe_name)


class DocumentType(models.TextChoices):
    FIR = "FIR", "FIR (First Information Report)"
    COMPLAINT = "COMPLAINT", "Complaint"
    POLICE_REPORT = "POLICE_REPORT", "Police Report / Charge Sheet"
    PETITION = "PETITION", "Petition / Written Submission"
    WITNESS_STATEMENT = "WITNESS_STATEMENT", "Witness Statement"
    COURT_ORDER = "COURT_ORDER", "Court Order / Judgment"
    DOCUMENTARY_EVIDENCE = "DOCUMENTARY_EVIDENCE", "Documentary Evidence"
    ELECTRONIC_EVIDENCE = "ELECTRONIC_EVIDENCE", "Electronic / Digital Evidence"
    FORENSIC_REPORT = "FORENSIC_REPORT", "Forensic Report"
    OTHER = "OTHER", "Other"


class ExtractionStatus(models.TextChoices):
    PENDING = "PENDING", "Pending"
    IN_PROGRESS = "IN_PROGRESS", "Extraction In Progress"
    COMPLETED = "COMPLETED", "Completed"
    PARTIAL = "PARTIAL", "Partially Extracted (errors on some pages)"
    FAILED = "FAILED", "Failed"
    NEEDS_OCR = "NEEDS_OCR", "Needs OCR (no text layer found)"


class CaseDocument(models.Model):
    """
    An uploaded document linked to a case.
    The `file` field stores the original binary; extracted text lives in DocumentPage.
    """

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    case = models.ForeignKey(Case, on_delete=models.CASCADE, related_name="documents")
    document_type = models.CharField(
        max_length=30,
        choices=DocumentType.choices,
        default=DocumentType.OTHER,
    )
    title = models.CharField(
        max_length=500,
        blank=True,
        help_text="Human-readable title, e.g. 'FIR No. 123/2024'.",
    )
    file = models.FileField(upload_to=document_upload_path)
    original_filename = models.CharField(max_length=255)
    mime_type = models.CharField(max_length=100, blank=True)

    # Integrity
    sha256_hash = models.CharField(
        max_length=64,
        blank=True,
        help_text="SHA-256 hex digest of the original uploaded file.",
    )
    file_size_bytes = models.PositiveBigIntegerField(default=0)

    # Extraction state
    extraction_status = models.CharField(
        max_length=20,
        choices=ExtractionStatus.choices,
        default=ExtractionStatus.PENDING,
    )
    page_count = models.PositiveIntegerField(default=0)
    extraction_error = models.TextField(
        blank=True,
        help_text="Top-level extraction error message, if any.",
    )
    injection_check = models.JSONField(
        default=dict, blank=True,
        help_text="Result of the prompt-injection scan "
                  "(ai/extraction/injection_detector.py). A warning only.",
    )

    # Document classification confidence (AI-assigned, human-correctable)
    predicted_type = models.CharField(
        max_length=30,
        choices=DocumentType.choices,
        blank=True,
        help_text="AI-predicted document type (requires human confirmation).",
    )
    type_confirmed_by_human = models.BooleanField(default=False)

    # Provenance
    uploader = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True,
        related_name="uploaded_documents",
    )
    uploaded_at = models.DateTimeField(auto_now_add=True)
    document_date = models.DateField(
        null=True,
        blank=True,
        help_text="Date the document was issued or signed (if known).",
    )
    source_description = models.TextField(
        blank=True,
        help_text="Provenance notes, e.g. 'Received from Police Station XYZ on ...'",
    )

    class Meta:
        ordering = ["-uploaded_at"]
        verbose_name = "case document"
        verbose_name_plural = "case documents"

    def __str__(self) -> str:
        return f"{self.get_document_type_display()} — {self.original_filename} ({self.case.case_number})"

    @property
    def is_pdf(self) -> bool:
        return self.mime_type == "application/pdf" or self.original_filename.lower().endswith(".pdf")

    @property
    def is_docx(self) -> bool:
        return (
            self.mime_type
            in (
                "application/vnd.openxmlformats-officedocument.wordprocessingml.document",
                "application/msword",
            )
            or self.original_filename.lower().endswith(".docx")
        )


class DocumentPage(models.Model):
    """
    Extracted text for a single page (or logical section) of a document.
    For DOCX files, each paragraph block maps to a synthetic 'page'.
    """

    document = models.ForeignKey(
        CaseDocument, on_delete=models.CASCADE, related_name="pages"
    )
    page_number = models.PositiveIntegerField(
        help_text="1-indexed page number."
    )
    raw_text = models.TextField(
        blank=True,
        help_text="Extracted text exactly as returned by the extractor.",
    )
    char_count = models.PositiveIntegerField(default=0)
    extraction_confidence = models.FloatField(
        null=True,
        blank=True,
        help_text="Confidence score from OCR engine (0–1), null for digital text.",
    )
    has_text = models.BooleanField(
        default=True,
        help_text="False if the page has no detectable text (image-only page).",
    )
    error_notes = models.TextField(
        blank=True,
        help_text="Any extraction warnings or errors specific to this page.",
    )
    extracted_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["document", "page_number"]
        unique_together = [("document", "page_number")]
        verbose_name = "document page"
        verbose_name_plural = "document pages"

    def __str__(self) -> str:
        return f"{self.document.original_filename} — page {self.page_number}"

    def save(self, *args, **kwargs):
        self.char_count = len(self.raw_text)
        super().save(*args, **kwargs)


class ExtractionCorrection(models.Model):
    """
    When a reviewer corrects the extracted text of a page, the original is
    preserved here alongside the corrected version.  Multiple corrections per
    page are allowed; the most recent is the active version.
    """

    page = models.ForeignKey(
        DocumentPage, on_delete=models.CASCADE, related_name="corrections"
    )
    original_text = models.TextField(
        help_text="The raw_text value before this correction was applied.",
    )
    corrected_text = models.TextField()
    correction_reason = models.TextField(
        blank=True,
        help_text="Why this correction was made.",
    )
    corrected_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True,
        related_name="extraction_corrections",
    )
    corrected_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["-corrected_at"]
        verbose_name = "extraction correction"
        verbose_name_plural = "extraction corrections"

    def __str__(self) -> str:
        return f"Correction to {self.page} by {self.corrected_by} at {self.corrected_at}"
