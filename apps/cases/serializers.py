"""
cases.serializers
──────────────────
"""

from rest_framework import serializers

from .models import Case, CaseParty, DisputedIssue, ProceduralEvent


class CasePartySerializer(serializers.ModelSerializer):
    role_display = serializers.CharField(source="get_role_display", read_only=True)

    class Meta:
        model = CaseParty
        fields = [
            "id",
            "role",
            "role_display",
            "name",
            "alias",
            "age",
            "address",
            "identification",
            "representative_name",
            "representative_bar_no",
            "notes",
            "created_at",
        ]
        read_only_fields = ["id", "created_at"]


class ProceduralEventSerializer(serializers.ModelSerializer):
    recorded_by_username = serializers.CharField(
        source="recorded_by.username", read_only=True
    )

    class Meta:
        model = ProceduralEvent
        fields = [
            "id",
            "event_date",
            "event_type",
            "description",
            "stage_after",
            "recorded_by",
            "recorded_by_username",
            "source_document",
            "created_at",
        ]
        read_only_fields = ["id", "recorded_by", "recorded_by_username", "created_at"]


class DisputedIssueSerializer(serializers.ModelSerializer):
    issue_type_display = serializers.CharField(source="get_issue_type_display", read_only=True)
    status_display = serializers.CharField(source="get_status_display", read_only=True)

    class Meta:
        model = DisputedIssue
        fields = [
            "id",
            "issue_type",
            "issue_type_display",
            "description",
            "status",
            "status_display",
            "prosecution_position",
            "defence_position",
            "resolution_note",
            "version",
            "supersedes",
            "ai_identified",
            "created_at",
            "updated_at",
        ]
        read_only_fields = ["id", "version", "created_at", "updated_at"]


class CaseListSerializer(serializers.ModelSerializer):
    """Lightweight serializer for list views."""

    stage_display = serializers.CharField(source="get_stage_display", read_only=True)
    category_display = serializers.CharField(source="get_category_display", read_only=True)
    created_by_username = serializers.CharField(
        source="created_by.username", read_only=True
    )

    class Meta:
        model = Case
        fields = [
            "id",
            "case_number",
            "title",
            "category",
            "category_display",
            "stage",
            "stage_display",
            "court_name",
            "jurisdiction_district",
            "jurisdiction_state",
            "incident_date",
            "is_synthetic",
            "created_by_username",
            "created_at",
            "updated_at",
        ]


class CaseDetailSerializer(serializers.ModelSerializer):
    """Full serializer including nested parties, events, and issues."""

    stage_display = serializers.CharField(source="get_stage_display", read_only=True)
    category_display = serializers.CharField(source="get_category_display", read_only=True)
    created_by_username = serializers.CharField(
        source="created_by.username", read_only=True
    )
    parties = CasePartySerializer(many=True, read_only=True)
    events = ProceduralEventSerializer(many=True, read_only=True)
    disputed_issues = DisputedIssueSerializer(many=True, read_only=True)

    class Meta:
        model = Case
        fields = [
            "id",
            "case_number",
            "title",
            "category",
            "category_display",
            "stage",
            "stage_display",
            "court_name",
            "jurisdiction_district",
            "jurisdiction_state",
            "incident_date",
            "incident_location",
            "incident_summary",
            "applicable_acts",
            "legal_version_note",
            "is_synthetic",
            "created_by",
            "created_by_username",
            "created_at",
            "updated_at",
            "parties",
            "events",
            "disputed_issues",
        ]
        read_only_fields = ["id", "created_by", "created_at", "updated_at"]


class CaseCreateSerializer(serializers.ModelSerializer):
    """Used for POST /api/cases/. Accepts optional nested parties."""

    parties = CasePartySerializer(many=True, required=False)

    class Meta:
        model = Case
        fields = [
            "case_number",
            "title",
            "category",
            "stage",
            "court_name",
            "jurisdiction_district",
            "jurisdiction_state",
            "incident_date",
            "incident_location",
            "incident_summary",
            "applicable_acts",
            "legal_version_note",
            "is_synthetic",
            "parties",
        ]

    def create(self, validated_data):
        parties_data = validated_data.pop("parties", [])
        case = Case.objects.create(**validated_data)
        for party_data in parties_data:
            CaseParty.objects.create(case=case, **party_data)
        return case
