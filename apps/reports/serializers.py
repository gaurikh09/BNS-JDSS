"""reports.serializers"""

from rest_framework import serializers
from .models import DecisionSupportReport, ReportSection, ReportStatus


class ReportSectionSerializer(serializers.ModelSerializer):
    status_display   = serializers.CharField(source="get_status_display", read_only=True)
    active_content   = serializers.CharField(read_only=True)
    reviewed_by_name = serializers.CharField(source="reviewed_by.username", read_only=True)
    ai_label         = serializers.SerializerMethodField()
    cited_sections   = serializers.SerializerMethodField()

    class Meta:
        model  = ReportSection
        fields = [
            "id", "report", "section_number", "section_title",
            "original_content", "reviewed_content", "active_content",
            "source_refs",
            "status", "status_display",
            "reviewer_note", "reviewed_by", "reviewed_by_name", "reviewed_at",
            "ai_label", "cited_sections", "created_at",
        ]
        read_only_fields = [
            "id", "report", "section_number", "section_title",
            "original_content", "active_content", "cited_sections",
            "reviewed_by", "reviewed_by_name", "reviewed_at",
            "ai_label", "created_at",
        ]

    def get_cited_sections(self, obj) -> list:
        from apps.legal_sources.bilingual import cited_sections
        return cited_sections(obj.source_refs)

    def get_ai_label(self, obj) -> str:
        if obj.reviewed_content.strip():
            return "REVIEWER-EDITED content (original AI content preserved in original_content)."
        return "AI-GENERATED content — requires human review before reliance."


class ReportListSerializer(serializers.ModelSerializer):
    status_display       = serializers.CharField(source="get_status_display", read_only=True)
    generated_by_name    = serializers.CharField(source="generated_by.username", read_only=True)
    reviewed_by_name     = serializers.CharField(source="reviewed_by.username", read_only=True)
    section_count        = serializers.SerializerMethodField()
    sections_reviewed    = serializers.SerializerMethodField()

    class Meta:
        model  = DecisionSupportReport
        fields = [
            "id", "case", "analysis", "version",
            "stage_at_report", "status", "status_display",
            "report_title",
            "section_count", "sections_reviewed",
            "generated_by_name", "generated_at",
            "reviewed_by_name", "reviewed_at",
        ]
        read_only_fields = fields

    def get_section_count(self, obj) -> int:
        return obj.sections.count()

    def get_sections_reviewed(self, obj) -> int:
        return obj.sections.exclude(status="PENDING").count()


class ReportDetailSerializer(serializers.ModelSerializer):
    status_display    = serializers.CharField(source="get_status_display", read_only=True)
    generated_by_name = serializers.CharField(source="generated_by.username", read_only=True)
    reviewed_by_name  = serializers.CharField(source="reviewed_by.username", read_only=True)
    sections          = ReportSectionSerializer(many=True, read_only=True)
    top_label         = serializers.SerializerMethodField()

    class Meta:
        model  = DecisionSupportReport
        fields = [
            "id", "case", "analysis", "version",
            "stage_at_report", "status", "status_display",
            "report_title", "ai_disclaimer", "top_label",
            # Judicial decision — separate field, reviewer-only
            "judicial_decision",
            "judicial_decision_recorded_by", "judicial_decision_recorded_at",
            "generated_by", "generated_by_name", "generated_at",
            "reviewed_by", "reviewed_by_name", "reviewed_at",
            "supersedes",
            "sections",
        ]
        read_only_fields = [
            "id", "case", "analysis", "version",
            "stage_at_report", "ai_disclaimer", "top_label",
            "generated_by", "generated_by_name", "generated_at",
            "reviewed_by", "reviewed_by_name", "reviewed_at",
            "judicial_decision_recorded_by", "judicial_decision_recorded_at",
        ]

    def get_top_label(self, obj) -> str:
        return (
            "⚠  AI-GENERATED DECISION SUPPORT — NOT A JUDICIAL ORDER  ⚠\n"
            "This report was produced by BNS-JDSS, an educational research prototype.\n"
            "It requires review by a qualified legal professional.\n"
            "The AI does not determine guilt, innocence, or admissibility."
        )


class GenerateReportSerializer(serializers.Serializer):
    case     = serializers.UUIDField()
    analysis = serializers.UUIDField(required=False, allow_null=True)


class RecordJudicialDecisionSerializer(serializers.Serializer):
    judicial_decision = serializers.CharField(min_length=10)
    confirmation      = serializers.CharField(
        help_text=(
            "Must be set to 'I confirm this is the actual court decision, "
            "not an AI output.' to prevent accidental misuse."
        )
    )

    def validate_confirmation(self, value):
        expected = (
            "I confirm this is the actual court decision, not an AI output."
        )
        if value.strip() != expected:
            raise serializers.ValidationError(
                f"confirmation must be exactly: \"{expected}\""
            )
        return value
