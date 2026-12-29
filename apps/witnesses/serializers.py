"""witnesses.serializers"""

from rest_framework import serializers
from .models import InconsistencyResolution, StatementInconsistency, Witness, WitnessStatement


class WitnessListSerializer(serializers.ModelSerializer):
    role_display            = serializers.CharField(source="get_role_display",            read_only=True)
    party_alignment_display = serializers.CharField(source="get_party_alignment_display", read_only=True)
    statement_count         = serializers.SerializerMethodField()

    class Meta:
        model  = Witness
        fields = [
            "id", "case",
            "name", "alias", "age",
            "role", "role_display",
            "party_alignment", "party_alignment_display",
            "is_protected",
            "statement_count",
            "created_at",
        ]
        read_only_fields = ["id", "statement_count", "created_at"]

    def get_statement_count(self, obj) -> int:
        return obj.statements.count()

    def to_representation(self, instance):
        data = super().to_representation(instance)
        # Mask name for protected witnesses (non-reviewer callers)
        request = self.context.get("request")
        user    = getattr(request, "user", None)
        if instance.is_protected:
            role = getattr(user, "role", "")
            if role not in ("ADMIN", "REVIEWER"):
                data["name"]         = data["alias"] or f"Protected Witness"
                data["address"]      = "[PROTECTED]"
                data["contact_info"] = "[PROTECTED]"
        return data


class WitnessDetailSerializer(serializers.ModelSerializer):
    role_display            = serializers.CharField(source="get_role_display",            read_only=True)
    party_alignment_display = serializers.CharField(source="get_party_alignment_display", read_only=True)
    registered_by_username  = serializers.CharField(source="registered_by.username",      read_only=True)

    class Meta:
        model  = Witness
        fields = [
            "id", "case",
            "name", "alias", "age", "address", "contact_info", "occupation",
            "role", "role_display",
            "party_alignment", "party_alignment_display",
            "relationship_to_case",
            "source_document_refs",
            "is_protected", "protection_order_ref",
            "registered_by_username",
            "created_at", "updated_at",
        ]
        read_only_fields = ["id", "registered_by_username", "created_at", "updated_at"]

    def to_representation(self, instance):
        data    = super().to_representation(instance)
        request = self.context.get("request")
        user    = getattr(request, "user", None)
        if instance.is_protected:
            role = getattr(user, "role", "")
            if role not in ("ADMIN", "REVIEWER"):
                for field in ("name", "address", "contact_info"):
                    data[field] = "[PROTECTED — requires Reviewer access]"
        return data


class WitnessCreateSerializer(serializers.ModelSerializer):
    class Meta:
        model  = Witness
        fields = [
            "case", "name", "alias", "age", "address", "contact_info",
            "occupation", "role", "party_alignment",
            "relationship_to_case", "source_document_refs",
            "is_protected", "protection_order_ref",
        ]


class WitnessStatementSerializer(serializers.ModelSerializer):
    examination_type_display = serializers.CharField(source="get_examination_type_display", read_only=True)
    entered_by_username      = serializers.CharField(source="entered_by.username",          read_only=True)
    ai_observations_label    = serializers.SerializerMethodField()

    class Meta:
        model  = WitnessStatement
        fields = [
            "id", "witness",
            "examination_type", "examination_type_display",
            "version_number",
            "statement_text", "summary",
            # AI observations — always carry the label
            "ai_observations", "ai_observations_label", "ai_observations_model",
            "statement_date", "recorded_by",
            "source_document", "page_references",
            "court_finding",
            "entered_by", "entered_by_username",
            "created_at", "updated_at",
        ]
        read_only_fields = [
            "id", "version_number", "entered_by",
            "entered_by_username", "created_at", "updated_at",
        ]
        # version_number is managed by validate() — exclude from unique_together check
        validators = []

    def get_ai_observations_label(self, obj) -> str:
        return (
            "AI-GENERATED OBSERVATIONS — This is NOT a credibility or reliability finding. "
            "Credibility determinations are exclusively for the appropriate human decision-maker."
        )

    def validate(self, attrs):
        """
        Auto-assign version_number before unique_together validation runs.
        The version is computed as max(existing) + 1 for this witness+exam_type.
        """
        witness    = attrs.get("witness")
        exam_type  = attrs.get("examination_type")
        if witness and exam_type:
            last = WitnessStatement.objects.filter(
                witness=witness, examination_type=exam_type
            ).order_by("-version_number").first()
            attrs["version_number"] = (last.version_number + 1) if last else 1
        return attrs


class StatementInconsistencySerializer(serializers.ModelSerializer):
    resolution_display   = serializers.CharField(source="get_resolution_display",    read_only=True)
    severity_display     = serializers.CharField(source="get_severity_hint_display", read_only=True)
    resolved_by_username = serializers.CharField(source="resolved_by.username",      read_only=True)
    ai_label             = serializers.SerializerMethodField()

    class Meta:
        model  = StatementInconsistency
        fields = [
            "id", "witness",
            "statement_a", "statement_b",
            "passage_a", "passage_b",
            # AI explanation — always carry the label
            "ai_explanation", "ai_label", "ai_model",
            "severity_hint", "severity_display",
            "resolution", "resolution_display",
            "resolution_note",
            "resolved_by", "resolved_by_username", "resolved_at",
            "detected_at",
        ]
        read_only_fields = [
            "id", "detected_at", "resolved_by_username",
        ]

    def get_ai_label(self, obj) -> str:
        return (
            "AI-GENERATED — This inconsistency flag is NOT a finding of fact. "
            "Whether it is material is exclusively for the appropriate human decision-maker."
        )
