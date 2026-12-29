"""
datasets.models
───────────────
Annotation schema models for BNS-JDSS dataset creation.

This app stores labelled examples for:
A. Legal named-entity recognition (LegalNER)
B. Evidence-to-claim relationship classification
C. Contradiction detection
D. Retrieval evaluation benchmark

Design principles
-----------------
1. Every annotation references its source document and exact text span.
2. Reviewed labels are separate from unreviewed LLM-generated suggestions.
3. Annotation schemas are versioned so label changes are tracked.
4. Labels describe relationships and classifications — never guilt, innocence,
   credibility, or admissibility determinations.
5. Train/test split metadata is stored to prevent leakage.
"""

import uuid
from django.conf import settings
from django.db import models


# ── Enumerations ───────────────────────────────────────────────────────

class NERLabel(models.TextChoices):
    PERSON             = "PERSON",             "Person"
    ORGANIZATION       = "ORGANIZATION",       "Organization"
    DATE               = "DATE",               "Date"
    LOCATION           = "LOCATION",           "Location"
    CASE_NUMBER        = "CASE_NUMBER",        "Case Number"
    LEGAL_PROVISION    = "LEGAL_PROVISION",    "Legal Provision"
    ALLEGATION         = "ALLEGATION",          "Allegation"
    EVIDENCE_REFERENCE = "EVIDENCE_REFERENCE", "Evidence Reference"
    WITNESS_REFERENCE  = "WITNESS_REFERENCE",  "Witness Reference"
    PROCEDURAL_EVENT   = "PROCEDURAL_EVENT",   "Procedural Event"


class ReviewerStatus(models.TextChoices):
    UNREVIEWED    = "UNREVIEWED",    "Unreviewed (LLM-suggested)"
    REVIEWED      = "REVIEWED",      "Human Reviewed"
    REJECTED      = "REJECTED",      "Rejected by Reviewer"
    NEEDS_REVISION= "NEEDS_REVISION","Needs Revision"


class EvidenceClaimLabel(models.TextChoices):
    SUPPORTS               = "SUPPORTS",                "Supports"
    CONTRADICTS            = "CONTRADICTS",              "Contradicts"
    CONTEXTUAL             = "CONTEXTUAL",              "Contextual (neither supports nor contradicts)"
    INSUFFICIENT_INFORMATION= "INSUFFICIENT_INFORMATION","Insufficient Information"
    POTENTIAL_PROCEDURAL_ISSUE = "POTENTIAL_PROCEDURAL_ISSUE", "Potential Procedural Issue"


class ContradictionLabel(models.TextChoices):
    DIRECT_CONTRADICTION  = "DIRECT_CONTRADICTION",  "Direct Contradiction"
    POSSIBLE_INCONSISTENCY= "POSSIBLE_INCONSISTENCY","Possible Inconsistency"
    CONSISTENT            = "CONSISTENT",            "Consistent"
    DIFFERENT_CONTEXT     = "DIFFERENT_CONTEXT",     "Different Context"
    INSUFFICIENT_INFORMATION = "INSUFFICIENT_INFORMATION", "Insufficient Information"


class SplitType(models.TextChoices):
    TRAIN    = "TRAIN",    "Training"
    VALIDATION = "VALIDATION", "Validation"
    TEST     = "TEST",     "Test"
    UNSPLIT  = "UNSPLIT",  "Unassigned"


# ── LegalNERAnnotation ─────────────────────────────────────────────────

class LegalNERAnnotation(models.Model):
    """
    A single named-entity annotation on a legal document.

    Labels: PERSON, ORGANIZATION, DATE, LOCATION, CASE_NUMBER,
    LEGAL_PROVISION, ALLEGATION, EVIDENCE_REFERENCE,
    WITNESS_REFERENCE, PROCEDURAL_EVENT
    """

    id              = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    document_id     = models.UUIDField(help_text="ID of the source CaseDocument.")
    source_type     = models.CharField(max_length=50, blank=True,
                                       help_text="Document type (FIR, complaint, etc.).")

    # Text span
    start_char      = models.IntegerField(help_text="Start character offset in the document text.")
    end_char        = models.IntegerField(help_text="End character offset (exclusive).")
    text_span       = models.TextField(help_text="The exact text that was annotated.")

    # Label
    label           = models.CharField(max_length=25, choices=NERLabel.choices)
    # Machine suggestion, kept unchanged when a reviewer corrects `label`, so
    # agreement between the tagger and reviewers can be measured.
    # Blank for spans a person added by hand.
    ai_suggested_label = models.CharField(max_length=25, blank=True, default="")
    suggestion_source  = models.CharField(max_length=20, blank=True, default="",
                                          help_text="'rule' or 'model' for machine suggestions.")

    # Provenance
    annotation      = models.TextField(blank=True,
                                       help_text="Optional note about this annotation.")
    annotation_version = models.CharField(max_length=20, default="1.0",
                                          help_text="Schema version when this was created.")
    reviewer_status = models.CharField(max_length=20, choices=ReviewerStatus.choices,
                                        default=ReviewerStatus.UNREVIEWED)
    reviewed_by     = models.ForeignKey(settings.AUTH_USER_MODEL,
                                        on_delete=models.SET_NULL, null=True, blank=True,
                                        related_name="ner_annotations_reviewed")
    reviewed_at     = models.DateTimeField(null=True, blank=True)

    # Train/test split
    split           = models.CharField(max_length=10, choices=SplitType.choices,
                                        default=SplitType.UNSPLIT)

    created_at      = models.DateTimeField(auto_now_add=True)
    updated_at      = models.DateTimeField(auto_now=True)

    class Meta:
        ordering        = ["document_id", "start_char"]
        verbose_name    = "legal NER annotation"
        verbose_name_plural = "legal NER annotations"
        indexes = [
            models.Index(fields=["label"]),
            models.Index(fields=["split"]),
            models.Index(fields=["reviewer_status"]),
        ]

    def __str__(self) -> str:
        return f"[{self.label}] \"{self.text_span[:40]}…\" — doc:{self.document_id}"


# ── EvidenceClaimRelationship ──────────────────────────────────────────

class EvidenceClaimRelationship(models.Model):
    """
    A labelled relationship between a factual claim and an evidence item.

    Labels: SUPPORTS, CONTRADICTS, CONTEXTUAL,
    INSUFFICIENT_INFORMATION, POTENTIAL_PROCEDURAL_ISSUE

    These labels describe the relationship between a particular claim
    and a piece of material. They do NOT represent a conclusion about
    guilt, innocence, credibility, or admissibility.
    """

    id              = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    case_id         = models.UUIDField(help_text="Case ID.")
    claim_id        = models.UUIDField(help_text="Claim ID from submissions.Claim.")
    evidence_id     = models.UUIDField(help_text="EvidenceItem ID.")
    source_document_id = models.UUIDField(null=True, blank=True,
                                          help_text="Document containing the supporting passage.")

    # The passage or page reference
    passage_reference = models.TextField(blank=True,
                                          help_text="Exact passage or page reference supporting the label.")
    page_reference    = models.CharField(max_length=50, blank=True)

    # Label
    relationship_label = models.CharField(max_length=30, choices=EvidenceClaimLabel.choices)

    # Rationale
    annotation_rationale = models.TextField(blank=True,
        help_text="Why this relationship label was assigned.")
    reviewer_status     = models.CharField(max_length=20, choices=ReviewerStatus.choices,
                                           default=ReviewerStatus.UNREVIEWED)
    reviewed_by         = models.ForeignKey(settings.AUTH_USER_MODEL,
                                             on_delete=models.SET_NULL, null=True, blank=True,
                                             related_name="evidence_claim_relationships_reviewed")
    reviewed_at         = models.DateTimeField(null=True, blank=True)

    # Split
    split               = models.CharField(max_length=10, choices=SplitType.choices,
                                           default=SplitType.UNSPLIT)

    created_at          = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering        = ["case_id", "claim_id"]
        verbose_name    = "evidence-claim relationship"
        verbose_name_plural = "evidence-claim relationships"
        indexes = [
            models.Index(fields=["relationship_label"]),
            models.Index(fields=["split"]),
        ]

    def __str__(self) -> str:
        return f"[{self.get_relationship_label_display()}] claim:{self.claim_id} ↔ evidence:{self.evidence_id}"


# ── ContradictionExample ───────────────────────────────────────────────

class ContradictionExample(models.Model):
    """
    A labelled example for contradiction detection between two text passages.

    Labels: DIRECT_CONTRADICTION, POSSIBLE_INCONSISTENCY, CONSISTENT,
    DIFFERENT_CONTEXT, INSUFFICIENT_INFORMATION

    Distinguishes genuine conflicts from differences in wording, dates
    referring to different events, incomplete statements, and differences
    in context.
    """

    id              = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    case_id         = models.UUIDField(null=True, blank=True, help_text="Case ID if applicable.")

    # Text pairs
    text_a          = models.TextField(help_text="First text passage.")
    text_b          = models.TextField(help_text="Second text passage.")
    source_a        = models.CharField(max_length=200, blank=True,
                                       help_text="Source of text A (document type, page).")
    source_b        = models.CharField(max_length=200, blank=True,
                                       help_text="Source of text B (document type, page).")
    passage_ref_a   = models.TextField(blank=True, help_text="Exact passage reference A.")
    passage_ref_b   = models.TextField(blank=True, help_text="Exact passage reference B.")

    # Label
    relationship_label = models.CharField(max_length=30, choices=ContradictionLabel.choices)
    ai_relationship_label = models.CharField(
        max_length=30, choices=ContradictionLabel.choices, blank=True,
        help_text="Label the AI assigned. Kept when a reviewer changes relationship_label, "
                  "so AI accuracy can be measured.",
    )

    # Explanation
    explanation     = models.TextField(blank=True,
        help_text="Why this label was assigned. AI explanations are labelled.")
    is_ai_generated = models.BooleanField(default=False,
        help_text="True if the explanation was AI-generated (requires human review).")
    reviewer_status = models.CharField(max_length=20, choices=ReviewerStatus.choices,
                                        default=ReviewerStatus.UNREVIEWED)
    reviewed_by     = models.ForeignKey(settings.AUTH_USER_MODEL,
                                        on_delete=models.SET_NULL, null=True, blank=True,
                                        related_name="contradiction_examples_reviewed")
    reviewed_at     = models.DateTimeField(null=True, blank=True)

    # Split
    split           = models.CharField(max_length=10, choices=SplitType.choices,
                                        default=SplitType.UNSPLIT)

    created_at      = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering        = ["-created_at"]
        verbose_name    = "contradiction example"
        verbose_name_plural = "contradiction examples"
        indexes = [
            models.Index(fields=["relationship_label"]),
            models.Index(fields=["split"]),
        ]

    def __str__(self) -> str:
        return f"[{self.get_relationship_label_display()}] \"{self.text_a[:30]}…\" vs \"{self.text_b[:30]}…\""


# ── RetrievalBenchmarkItem ─────────────────────────────────────────────

class RetrievalBenchmarkItem(models.Model):
    """
    A single retrieval evaluation benchmark example.

    Each item has a user query, optional case context, and a set of
    manually verified relevant source/passage IDs.

    Includes queries where the available sources do NOT support a
    reliable answer, so the system must say "I don't know" rather
    than hallucinate.
    """

    id              = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    query_id        = models.CharField(max_length=50, unique=True,
                                       help_text="Unique query identifier, e.g. 'RBQ-001'.")
    user_query      = models.TextField(help_text="The search query text.")
    case_context    = models.TextField(blank=True,
                                       help_text="Optional case context for the query.")

    # Relevant sources (manually verified)
    relevant_source_ids   = models.JSONField(default=list,
        help_text="List of legal_sources.Section IDs that are relevant.")
    relevant_passage_ids  = models.JSONField(default=list,
        help_text="List of passage IDs (document_id, page_number) that are relevant.")

    # Query type classification
    QUERY_TYPES = [
        ("SPECIFIC_SECTION",   "Asking for a specific section"),
        ("CONDUCT_DESCRIPTION","Natural-language description of alleged conduct"),
        ("EXCEPTION_QUALIFICATION","Question involving exceptions or qualifications"),
        ("PROCEDURAL",         "Procedural question"),
        ("EVIDENCE_LAW",       "Evidence law question"),
        ("NO_ANSWER_AVAILABLE","Query where sources do not support a reliable answer"),
    ]
    query_type      = models.CharField(max_length=30, choices=QUERY_TYPES,
                                        default="SPECIFIC_SECTION")

    # Versioning
    source_version  = models.CharField(max_length=50, default="1.0",
                                        help_text="Legal KB version when relevance was verified.")
    reviewer_notes  = models.TextField(blank=True)
    reviewer_status = models.CharField(max_length=20, choices=ReviewerStatus.choices,
                                        default=ReviewerStatus.UNREVIEWED)
    reviewed_by     = models.ForeignKey(settings.AUTH_USER_MODEL,
                                        on_delete=models.SET_NULL, null=True, blank=True,
                                        related_name="retrieval_benchmark_reviewed")

    created_at      = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering        = ["query_id"]
        verbose_name    = "retrieval benchmark item"
        verbose_name_plural = "retrieval benchmark items"

    def __str__(self) -> str:
        return f"{self.query_id}: {self.user_query[:60]}…"
