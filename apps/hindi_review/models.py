"""
hindi_review.models
───────────────────
Human verification of the official Hindi text of statute sections.

Nothing here edits the legal_sources schema. One HindiSectionReview row exists
per Section. The OCR/auto text is kept read-only; the reviewer's corrected text
lives in title_hi / text_hi and is copied into Section only on approval.
"""
from django.conf import settings
from django.db import models


class ReviewStatus(models.TextChoices):
    PENDING = "pending", "Pending"
    APPROVED = "approved", "Approved"
    REJECTED = "rejected", "Rejected"
    NEEDS_SECOND_LOOK = "needs_second_look", "Needs second look"


class ReasonGroup(models.TextChoices):
    NEEDS_REVIEW = "needs_review", "Needs review (failed a check)"
    MISSING = "missing", "Missing"
    UNMATCHED = "unmatched", "Unmatched / merged"
    AUTO_VERIFIED = "auto_verified", "Auto-verified (optional human check)"


class HindiSectionReview(models.Model):
    section = models.OneToOneField(
        "legal_sources.Section", on_delete=models.CASCADE, related_name="hindi_review")
    status = models.CharField(
        max_length=20, choices=ReviewStatus.choices, default=ReviewStatus.PENDING, db_index=True)
    reason_group = models.CharField(max_length=20, choices=ReasonGroup.choices, db_index=True)
    reason_code = models.CharField(max_length=60, blank=True, default="")

    # Read-only originals (OCR for flagged sections, auto-verified text otherwise)
    ocr_title = models.CharField(max_length=500, blank=True, default="", editable=False)
    ocr_text = models.TextField(blank=True, default="", editable=False)
    ocr_source = models.CharField(max_length=300, blank=True, default="", editable=False)
    # Section.hindi_status / hindi_reason before any human action, for revert
    orig_hindi_status = models.CharField(max_length=20, blank=True, default="", editable=False)
    orig_hindi_reason = models.CharField(max_length=60, blank=True, default="", editable=False)
    orig_section_title_hi = models.CharField(max_length=500, blank=True, default="", editable=False)
    orig_section_text_hi = models.TextField(blank=True, default="", editable=False)

    # Corrected text (preloaded with the originals)
    title_hi = models.CharField(max_length=500, blank=True, default="")
    text_hi = models.TextField(blank=True, default="")

    # 1-based page numbers in the Hindi PDF; null when unknown
    page_start = models.PositiveIntegerField(null=True, blank=True)
    page_end = models.PositiveIntegerField(null=True, blank=True)

    reviewer = models.ForeignKey(
        settings.AUTH_USER_MODEL, null=True, blank=True,
        on_delete=models.SET_NULL, related_name="hindi_reviews")
    reviewed_at = models.DateTimeField(null=True, blank=True)
    notes = models.TextField(blank=True, default="")
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["section__act__code", "section_id"]

    def __str__(self) -> str:
        return f"Hindi review {self.section} [{self.status}]"

    @property
    def is_flagged(self) -> bool:
        return self.reason_group != ReasonGroup.AUTO_VERIFIED

    @property
    def edited(self) -> bool:
        return self.title_hi != self.ocr_title or self.text_hi != self.ocr_text


class HindiReviewRevision(models.Model):
    """One row per save / approve / reject, with full before and after."""
    review = models.ForeignKey(
        HindiSectionReview, on_delete=models.CASCADE, related_name="revisions")
    action = models.CharField(max_length=20)
    actor = models.ForeignKey(
        settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.SET_NULL,
        related_name="+")
    created_at = models.DateTimeField(auto_now_add=True)
    status_before = models.CharField(max_length=20)
    status_after = models.CharField(max_length=20)
    title_before = models.CharField(max_length=500, blank=True, default="")
    title_after = models.CharField(max_length=500, blank=True, default="")
    text_before = models.TextField(blank=True, default="")
    text_after = models.TextField(blank=True, default="")
    pages_before = models.CharField(max_length=30, blank=True, default="")
    pages_after = models.CharField(max_length=30, blank=True, default="")
    note = models.TextField(blank=True, default="")

    class Meta:
        ordering = ["-created_at", "-id"]


class HindiIndexState(models.Model):
    """Singleton: has Section Hindi text changed since the Hindi index was built?"""
    dirty = models.BooleanField(default=False)
    changed_at = models.DateTimeField(null=True, blank=True)
    last_rebuilt_at = models.DateTimeField(null=True, blank=True)

    @classmethod
    def get(cls) -> "HindiIndexState":
        obj, _ = cls.objects.get_or_create(pk=1)
        return obj
