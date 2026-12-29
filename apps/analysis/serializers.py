"""analysis.serializers"""

from rest_framework import serializers
from .models import AnalysisFinding, CaseAnalysis


class AnalysisFindingSerializer(serializers.ModelSerializer):
    finding_type_display = serializers.CharField(
        source="get_finding_type_display", read_only=True
    )
    review_status_display = serializers.CharField(
        source="get_review_status_display", read_only=True
    )
    ai_label = serializers.SerializerMethodField()
    cited_sections = serializers.SerializerMethodField()

    class Meta:
        model  = AnalysisFinding
        fields = [
            "id", "analysis", "finding_type", "finding_type_display",
            "sequence", "heading", "content",
            "source_refs",
            "confidence",
            "prosecution_position", "defence_position",
            "review_status", "review_status_display",
            "reviewer_note",
            "ai_label", "cited_sections",
            "created_at",
        ]
        read_only_fields = ["id", "ai_label", "cited_sections", "created_at"]

    def get_cited_sections(self, obj) -> list:
        """English + official Hindi text of each cited section (from the DB)."""
        from apps.legal_sources.bilingual import cited_sections
        return cited_sections(obj.source_refs)

    def get_ai_label(self, obj) -> str:
        return (
            "AI-GENERATED finding — requires human review. "
            "This is NOT a court finding or judicial determination."
        )


class CaseAnalysisListSerializer(serializers.ModelSerializer):
    status_display  = serializers.CharField(source="get_status_display", read_only=True)
    trigger_display = serializers.CharField(source="get_trigger_display", read_only=True)
    finding_count   = serializers.SerializerMethodField()
    created_by_username = serializers.CharField(
        source="created_by.username", read_only=True
    )

    class Meta:
        model  = CaseAnalysis
        fields = [
            "id", "case", "version",
            "trigger", "trigger_display",
            "stage_at_analysis",
            "status", "status_display",
            "llm_model", "embedding_model", "template_version",
            "sections_retrieved",
            "finding_count",
            "created_by_username",
            "started_at", "completed_at", "created_at",
        ]
        read_only_fields = fields

    def get_finding_count(self, obj) -> int:
        return obj.findings.count()


class CaseAnalysisDetailSerializer(serializers.ModelSerializer):
    status_display  = serializers.CharField(source="get_status_display", read_only=True)
    trigger_display = serializers.CharField(source="get_trigger_display", read_only=True)
    created_by_username = serializers.CharField(
        source="created_by.username", read_only=True
    )
    findings        = AnalysisFindingSerializer(many=True, read_only=True)
    disclaimer      = serializers.SerializerMethodField()

    class Meta:
        model  = CaseAnalysis
        fields = [
            "id", "case", "version",
            "trigger", "trigger_display",
            "stage_at_analysis",
            "status", "status_display",
            "llm_model", "embedding_model", "template_version",
            "retrieval_sources", "retrieval_query", "sections_retrieved",
            "case_snapshot",
            "executive_summary",
            "key_questions",
            "missing_information",
            "uncertainty_statement",
            "error_message",
            "created_by_username",
            "started_at", "completed_at", "created_at",
            "findings",
            "disclaimer",
        ]
        read_only_fields = fields

    def get_disclaimer(self, obj) -> str:
        return (
            "This document is AI-generated decision-support material produced by "
            "BNS-JDSS, an educational research prototype. It is NOT a judicial "
            "order, legal advice, or binding determination. All findings require "
            "review by a qualified legal professional before any reliance is placed "
            "on them. The AI does not determine guilt, innocence, or admissibility."
        )


class RunAnalysisSerializer(serializers.Serializer):
    """Request body for POST /api/analysis/run/"""
    case        = serializers.UUIDField()
    trigger     = serializers.ChoiceField(
        choices=[t[0] for t in CaseAnalysis.trigger.field.choices
                 if hasattr(CaseAnalysis, 'trigger')],
        default="MANUAL",
        required=False,
    )
    trigger_ref = serializers.CharField(max_length=100, default="", required=False)

    def validate_trigger(self, value):
        from .models import AnalysisTrigger
        valid = [t[0] for t in AnalysisTrigger.choices]
        if value not in valid:
            raise serializers.ValidationError(
                f"Invalid trigger. Choices: {valid}"
            )
        return value
