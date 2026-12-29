"""reviews.serializers"""

from rest_framework import serializers
from .models import ReviewFinding, ReviewSession


class ReviewFindingSerializer(serializers.ModelSerializer):
    action_display  = serializers.CharField(source="get_action_display",   read_only=True)
    reviewed_by_name= serializers.CharField(source="reviewed_by.username", read_only=True)
    ai_preserved_note = serializers.SerializerMethodField()

    class Meta:
        model  = ReviewFinding
        fields = [
            "id", "session",
            "analysis_finding", "report_section",
            "action", "action_display",
            "original_text", "revised_text",
            "reason",
            "reviewed_by", "reviewed_by_name", "reviewed_at",
            "used_for_training",
            "ai_preserved_note",
        ]
        read_only_fields = [
            "id", "reviewed_by", "reviewed_by_name",
            "reviewed_at", "ai_preserved_note",
        ]

    def get_ai_preserved_note(self, obj) -> str:
        return (
            "Original AI output is preserved in original_text and is never "
            "overwritten. This action does NOT trigger automatic model retraining."
        )


class ReviewSessionSerializer(serializers.ModelSerializer):
    status_display   = serializers.CharField(source="get_status_display", read_only=True)
    reviewer_name    = serializers.CharField(source="reviewer.username",  read_only=True)
    finding_count    = serializers.IntegerField(read_only=True)
    accepted_count   = serializers.IntegerField(read_only=True)
    rejected_count   = serializers.IntegerField(read_only=True)
    hallucination_count = serializers.IntegerField(read_only=True)
    findings         = ReviewFindingSerializer(many=True, read_only=True)

    class Meta:
        model  = ReviewSession
        fields = [
            "id", "case", "analysis", "report",
            "reviewer", "reviewer_name",
            "status", "status_display",
            "overall_comment",
            "finding_count", "accepted_count",
            "rejected_count", "hallucination_count",
            "started_at", "completed_at",
            "findings",
        ]
        read_only_fields = [
            "id", "reviewer", "reviewer_name",
            "finding_count", "accepted_count",
            "rejected_count", "hallucination_count",
            "started_at", "completed_at",
        ]


class ReviewFindingCreateSerializer(serializers.ModelSerializer):
    """For creating a new review action within a session."""
    session = serializers.UUIDField(write_only=True, required=False)

    class Meta:
        model  = ReviewFinding
        fields = [
            "session", "analysis_finding", "report_section",
            "action", "original_text", "revised_text", "reason",
        ]

    def validate(self, attrs):
        """Ensure exactly one target (analysis_finding or report_section) is set."""
        af = attrs.get("analysis_finding")
        rs = attrs.get("report_section")
        if af and rs:
            raise serializers.ValidationError(
                "Specify either analysis_finding OR report_section, not both."
            )
        if not af and not rs:
            raise serializers.ValidationError(
                "Either analysis_finding or report_section must be specified."
            )
        # Populate original_text from the target if not provided
        if not attrs.get("original_text"):
            if af:
                attrs["original_text"] = af.content
            elif rs:
                attrs["original_text"] = rs.original_content
        return attrs


class StartSessionSerializer(serializers.Serializer):
    case     = serializers.UUIDField()
    analysis = serializers.UUIDField(required=False, allow_null=True)
    report   = serializers.UUIDField(required=False, allow_null=True)
