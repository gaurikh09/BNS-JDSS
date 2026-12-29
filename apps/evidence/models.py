"""
evidence.models
────────────────
Evidence register for BNS-JDSS.

Design principles
-----------------
1. The AI must never autonomously declare an item authentic, admissible,
   or conclusive.  All such determinations require a human court finding.
2. Every chain-of-custody event is append-only (never deleted or edited).
3. Hash records are stored for integrity verification but a matching hash
   alone is NOT treated as proof of authenticity or admissibility.
4. Electronic files: original is preserved; all derived copies are logged.
5. Procedural status is driven by recorded court events, not by the AI.
"""

import uuid
from django.conf import settings
from django.db import models

from apps.cases.models import Case


# ── Enumerations ───────────────────────────────────────────────────────

class EvidenceCategory(models.TextChoices):
    PHYSICAL      = "PHYSICAL",      "Physical Evidence"
    DOCUMENTARY   = "DOCUMENTARY",   "Documentary Evidence"
    ELECTRONIC    = "ELECTRONIC",    "Electronic / Digital Evidence"
    FORENSIC      = "FORENSIC",      "Forensic Material"
    TESTIMONY     = "TESTIMONY",     "Witness Testimony"
    EXPERT        = "EXPERT",        "Expert Evidence"
    OTHER         = "OTHER",         "Other"


class EvidenceProceduralStatus(models.TextChoices):
    UPLOADED      = "UPLOADED",      "Uploaded / Received"
    DISCLOSED     = "DISCLOSED",     "Disclosed to Other Party"
    PRODUCED      = "PRODUCED",      "Produced Before Court"
    CHALLENGED    = "CHALLENGED",    "Challenged / Objected To"
    ADMITTED      = "ADMITTED",      "Admitted by Court"
    REJECTED      = "REJECTED",      "Rejected / Excluded by Court"
    MARKED        = "MARKED",        "Marked as Exhibit"
    OTHER         = "OTHER",         "Other"


class PartyReliance(models.TextChoices):
    PROSECUTION   = "PROSECUTION",   "Prosecution"
    DEFENCE       = "DEFENCE",       "Defence"
    COURT         = "COURT",         "Court (suo motu)"
    BOTH          = "BOTH",          "Both Parties"
    UNDETERMINED  = "UNDETERMINED",  "Not Yet Determined"


class CustodyEventType(models.TextChoices):
    COLLECTED     = "COLLECTED",     "Collected / Seized"
    TRANSFERRED   = "TRANSFERRED",   "Transferred to Another Custodian"
    RECEIVED      = "RECEIVED",      "Received from Previous Custodian"
    EXAMINED      = "EXAMINED",      "Examined / Tested"
    PACKAGED      = "PACKAGED",      "Packaged / Sealed"
    PRODUCED      = "PRODUCED",      "Produced Before Court"
    RETURNED      = "RETURNED",      "Returned / Released"
    DISPOSED      = "DISPOSED",      "Disposed / Destroyed (with court order)"
    COPIED        = "COPIED",        "Electronic Copy Made"
    OTHER         = "OTHER",         "Other"


class ReviewStatus(models.TextChoices):
    PENDING       = "PENDING",       "Pending Review"
    REVIEWED      = "REVIEWED",      "Reviewed by Authorised Reviewer"
    FLAGGED       = "FLAGGED",       "Flagged for Further Examination"


# ── EvidenceItem ───────────────────────────────────────────────────────

class EvidenceItem(models.Model):
    """
    A single item of evidence in the case register.

    The `ai_summary` field holds an AI-generated description and is
    always labelled as such.  It must never be confused with a court
    finding on admissibility or authenticity.
    """

    id          = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    case        = models.ForeignKey(Case, on_delete=models.CASCADE, related_name="evidence_items")

    # Identity
    evidence_ref = models.CharField(
        max_length=100,
        help_text="Human-assigned exhibit number or reference, e.g. 'Ex. P-1'.",
    )
    category    = models.CharField(max_length=20, choices=EvidenceCategory.choices)
    description = models.TextField(help_text="Factual description of the item.")

    # Source and collection
    source_description = models.TextField(
        blank=True,
        help_text="Where and how the item was obtained.",
    )
    collected_by    = models.CharField(max_length=255, blank=True)
    collection_date = models.DateField(null=True, blank=True)
    collection_location = models.CharField(max_length=500, blank=True)

    # Linked file (optional — for documentary / electronic evidence)
    document = models.ForeignKey(
        "documents.CaseDocument",
        on_delete=models.SET_NULL,
        null=True, blank=True,
        related_name="evidence_links",
        help_text="Linked uploaded document, if any.",
    )

    # Procedural state
    procedural_status = models.CharField(
        max_length=20,
        choices=EvidenceProceduralStatus.choices,
        default=EvidenceProceduralStatus.UPLOADED,
    )
    party_relying = models.CharField(
        max_length=20,
        choices=PartyReliance.choices,
        default=PartyReliance.UNDETERMINED,
    )

    # Related case issues (JSON list of DisputedIssue IDs)
    related_issue_ids = models.JSONField(
        default=list,
        help_text="IDs of DisputedIssue records this evidence relates to.",
    )

    # Arguments
    supporting_arguments = models.TextField(
        blank=True,
        help_text="Arguments in favour of this evidence (party-supplied).",
    )
    opposing_arguments = models.TextField(
        blank=True,
        help_text="Arguments against this evidence (party-supplied).",
    )

    # AI-generated summary — always labelled
    ai_summary = models.TextField(
        blank=True,
        help_text=(
            "AI-GENERATED summary. This is NOT a court finding. "
            "Do not treat as proof of authenticity or admissibility."
        ),
    )
    ai_summary_model = models.CharField(
        max_length=100, blank=True,
        help_text="Model / method that produced the AI summary.",
    )
    ai_summary_generated_at = models.DateTimeField(null=True, blank=True)

    # Review
    review_status = models.CharField(
        max_length=20,
        choices=ReviewStatus.choices,
        default=ReviewStatus.PENDING,
    )
    reviewed_by   = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True, blank=True,
        related_name="evidence_reviewed",
    )
    reviewed_at   = models.DateTimeField(null=True, blank=True)
    reviewer_notes = models.TextField(blank=True)

    # Audit
    registered_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True,
        related_name="evidence_registered",
    )
    created_at    = models.DateTimeField(auto_now_add=True)
    updated_at    = models.DateTimeField(auto_now=True)

    class Meta:
        ordering        = ["case", "evidence_ref"]
        unique_together = [("case", "evidence_ref")]
        verbose_name    = "evidence item"
        verbose_name_plural = "evidence items"

    def __str__(self) -> str:
        return f"{self.evidence_ref} [{self.get_category_display()}] — {self.case.case_number}"


# ── ChainOfCustodyEvent ────────────────────────────────────────────────

class ChainOfCustodyEvent(models.Model):
    """
    A single recorded event in the chain of custody.

    Append-only by convention: existing rows must never be modified.
    Every transfer, examination, or production is a new row.
    """

    evidence    = models.ForeignKey(
        EvidenceItem, on_delete=models.CASCADE, related_name="custody_events"
    )
    event_type  = models.CharField(max_length=20, choices=CustodyEventType.choices)
    event_date  = models.DateTimeField()
    actor       = models.CharField(
        max_length=300,
        help_text="Name and designation of the person/entity involved.",
    )
    from_custodian = models.CharField(max_length=300, blank=True)
    to_custodian   = models.CharField(max_length=300, blank=True)
    location       = models.CharField(max_length=500, blank=True)
    description    = models.TextField(blank=True)
    reference_document = models.CharField(
        max_length=300, blank=True,
        help_text="Panchnama number, court order, or other reference document.",
    )
    recorded_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True,
        related_name="custody_events_recorded",
    )
    created_at  = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering    = ["evidence", "event_date"]
        verbose_name = "chain of custody event"
        verbose_name_plural = "chain of custody events"

    def __str__(self) -> str:
        return (
            f"{self.get_event_type_display()} — {self.evidence.evidence_ref} "
            f"on {self.event_date:%Y-%m-%d}"
        )


# ── EvidenceIntegrityRecord ────────────────────────────────────────────

class EvidenceIntegrityRecord(models.Model):
    """
    Hash and metadata record for electronic evidence files.

    IMPORTANT: A matching hash alone does not prove authenticity
    or admissibility.  This record supports integrity verification
    only — it is not a court finding.
    """

    HASH_ALGORITHMS = [
        ("SHA256", "SHA-256"),
        ("SHA512", "SHA-512"),
        ("MD5",    "MD5 (not recommended for new records)"),
    ]

    evidence       = models.ForeignKey(
        EvidenceItem, on_delete=models.CASCADE, related_name="integrity_records"
    )
    hash_algorithm = models.CharField(max_length=10, choices=HASH_ALGORITHMS, default="SHA256")
    hash_value     = models.CharField(max_length=128)
    file_size_bytes = models.PositiveBigIntegerField(default=0)
    original_filename = models.CharField(max_length=500, blank=True)
    recorded_at    = models.DateTimeField(auto_now_add=True)
    recorded_by    = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True,
        related_name="integrity_records_created",
    )
    notes = models.TextField(
        blank=True,
        help_text=(
            "Context for this hash record. "
            "IMPORTANT: hash match does not prove authenticity or admissibility."
        ),
    )

    class Meta:
        ordering    = ["evidence", "-recorded_at"]
        verbose_name = "evidence integrity record"
        verbose_name_plural = "evidence integrity records"

    def __str__(self) -> str:
        return f"{self.hash_algorithm}:{self.hash_value[:12]}… for {self.evidence.evidence_ref}"
