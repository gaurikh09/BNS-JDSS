"""submissions.serializers"""

from rest_framework import serializers
from .models import Claim, ContradictionFlag, LegalCitation, Submission


class LegalCitationSerializer(serializers.ModelSerializer):
    verification_status_display = serializers.CharField(
        source="get_verification_status_display", read_only=True
    )
    citation_warning = serializers.SerializerMethodField()
    cited_section = serializers.SerializerMethodField()

    class Meta:
        model  = LegalCitation
        fields = [
            "id", "submission", "claim",
            "act_code", "section_number", "verbatim_text", "cited_for",
            "verification_status", "verification_status_display",
            "verified_section", "mismatch_note",
            "ai_extracted", "citation_warning", "cited_section",
            "created_at",
        ]
        read_only_fields = ["id", "citation_warning", "cited_section", "created_at"]

    def get_cited_section(self, obj):
        """Bilingual (English + official Hindi) text of the verified section."""
        if not obj.verified_section_id:
            return None
        from apps.legal_sources.bilingual import section_payload
        return section_payload(obj.verified_section)

    def get_citation_warning(self, obj) -> str | None:
        if obj.verification_status in ("UNVERIFIED", "NOT_FOUND", "HALLUCINATED", "MISMATCH"):
            return (
                f"WARNING: This citation is {obj.get_verification_status_display()}. "
                "Do not treat as an authoritative legal source until verified."
            )
        return None


class ClaimSerializer(serializers.ModelSerializer):
    claim_type_display = serializers.CharField(source="get_claim_type_display", read_only=True)
    allegation_label   = serializers.SerializerMethodField()
    citations          = LegalCitationSerializer(many=True, read_only=True)

    class Meta:
        model  = Claim
        fields = [
            "id", "submission", "claim_type", "claim_type_display",
            "claim_text", "source_passage", "page_reference",
            "legal_arguments", "evidence_refs", "witness_refs",
            "is_allegation", "allegation_label", "is_disputed",
            "ai_extracted", "ai_confidence", "human_verified",
            "language", "claim_text_en", "span_verified",
            "disputed_issue",
            "citations",
            "created_at", "updated_at",
        ]
        read_only_fields = ["id", "allegation_label", "language", "claim_text_en",
                            "span_verified", "created_at", "updated_at"]

    def get_allegation_label(self, obj) -> str:
        if obj.is_allegation:
            return (
                "ALLEGATION — This claim has not been judicially determined. "
                "It remains an allegation unless changed by a recorded court finding."
            )
        return "COURT FINDING — Status recorded by authorised reviewer from court record."


class ClaimCreateSerializer(serializers.ModelSerializer):
    class Meta:
        model  = Claim
        fields = [
            "submission", "claim_type", "claim_text", "source_passage",
            "page_reference", "legal_arguments", "evidence_refs", "witness_refs",
            "is_allegation", "is_disputed", "disputed_issue",
            "human_verified",
        ]


class SubmissionListSerializer(serializers.ModelSerializer):
    party_display           = serializers.CharField(source="get_party_display",           read_only=True)
    submission_type_display = serializers.CharField(source="get_submission_type_display", read_only=True)
    claim_count             = serializers.SerializerMethodField()
    citation_count          = serializers.SerializerMethodField()
    filed_by_username       = serializers.CharField(source="filed_by.username",           read_only=True)

    class Meta:
        model  = Submission
        fields = [
            "id", "case",
            "party", "party_display",
            "submission_type", "submission_type_display",
            "title", "filed_date", "stage",
            "version", "extraction_done", "input_language",
            "claim_count", "citation_count",
            "filed_by_username", "created_at",
        ]
        read_only_fields = fields

    def get_claim_count(self, obj) -> int:
        return obj.claims.count()

    def get_citation_count(self, obj) -> int:
        return obj.citations.count()


class SubmissionDetailSerializer(serializers.ModelSerializer):
    party_display           = serializers.CharField(source="get_party_display",           read_only=True)
    submission_type_display = serializers.CharField(source="get_submission_type_display", read_only=True)
    filed_by_username       = serializers.CharField(source="filed_by.username",           read_only=True)
    claims                  = ClaimSerializer(many=True, read_only=True)
    citations               = LegalCitationSerializer(many=True, read_only=True)
    ai_summary_label        = serializers.SerializerMethodField()

    class Meta:
        model  = Submission
        fields = [
            "id", "case",
            "party", "party_display",
            "submission_type", "submission_type_display",
            "title", "filed_date", "stage", "document",
            "summary",
            "ai_summary", "ai_summary_label",
            "version", "supersedes",
            "extraction_done", "extraction_model", "extraction_done_at",
            "input_language", "extraction_warning",
            "filed_by", "filed_by_username",
            "created_at", "updated_at",
            "claims", "citations",
        ]
        read_only_fields = [
            "id", "filed_by", "filed_by_username",
            "extraction_done", "extraction_model", "extraction_done_at",
            "input_language", "extraction_warning",
            "ai_summary_label", "created_at", "updated_at",
        ]

    def get_ai_summary_label(self, obj) -> str:
        return (
            "AI-GENERATED summary. This is NOT a court finding. "
            "Always refer to the source document for authoritative content."
        )


class SubmissionCreateSerializer(serializers.ModelSerializer):
    class Meta:
        model  = Submission
        fields = [
            "case", "party", "submission_type", "title",
            "filed_date", "stage", "document", "summary", "version", "supersedes",
        ]


class ContradictionFlagSerializer(serializers.ModelSerializer):
    severity_display    = serializers.CharField(source="get_severity_display",    read_only=True)
    status_display      = serializers.CharField(source="get_status_display",      read_only=True)
    resolved_by_username= serializers.CharField(source="resolved_by.username",   read_only=True)
    party_a             = serializers.CharField(source="claim_a.submission.get_party_display", read_only=True)
    party_b             = serializers.CharField(source="claim_b.submission.get_party_display", read_only=True)
    ai_label            = serializers.SerializerMethodField()

    class Meta:
        model  = ContradictionFlag
        fields = [
            "id", "case",
            "claim_a", "claim_b",
            "party_a", "party_b",
            "passage_a", "passage_b",
            "ai_explanation", "ai_label", "ai_model",
            "severity", "severity_display",
            "status", "status_display",
            "resolution_note",
            "resolved_by", "resolved_by_username", "resolved_at",
            "detected_at",
        ]
        read_only_fields = ["id", "detected_at", "resolved_by_username", "party_a", "party_b"]

    def get_ai_label(self, obj) -> str:
        return (
            "AI-GENERATED contradiction flag. This is NOT a finding of fact. "
            "A human reviewer must determine whether this contradiction is material."
        )
