"""evidence.serializers"""

from rest_framework import serializers
from .models import ChainOfCustodyEvent, EvidenceIntegrityRecord, EvidenceItem


class ChainOfCustodyEventSerializer(serializers.ModelSerializer):
    event_type_display = serializers.CharField(source="get_event_type_display", read_only=True)
    recorded_by_username = serializers.CharField(source="recorded_by.username", read_only=True)

    class Meta:
        model  = ChainOfCustodyEvent
        fields = [
            "id", "event_type", "event_type_display", "event_date",
            "actor", "from_custodian", "to_custodian", "location",
            "description", "reference_document",
            "recorded_by", "recorded_by_username", "created_at",
        ]
        read_only_fields = ["id", "recorded_by", "recorded_by_username", "created_at"]


class EvidenceIntegrityRecordSerializer(serializers.ModelSerializer):
    recorded_by_username = serializers.CharField(source="recorded_by.username", read_only=True)

    class Meta:
        model  = EvidenceIntegrityRecord
        fields = [
            "id", "hash_algorithm", "hash_value", "file_size_bytes",
            "original_filename", "recorded_at", "recorded_by_username", "notes",
        ]
        read_only_fields = fields


class EvidenceItemListSerializer(serializers.ModelSerializer):
    category_display          = serializers.CharField(source="get_category_display",          read_only=True)
    procedural_status_display = serializers.CharField(source="get_procedural_status_display", read_only=True)
    party_relying_display     = serializers.CharField(source="get_party_relying_display",     read_only=True)
    review_status_display     = serializers.CharField(source="get_review_status_display",     read_only=True)
    registered_by_username    = serializers.CharField(source="registered_by.username",        read_only=True)

    class Meta:
        model  = EvidenceItem
        fields = [
            "id", "case", "evidence_ref",
            "category", "category_display",
            "description",
            "procedural_status", "procedural_status_display",
            "party_relying", "party_relying_display",
            "review_status", "review_status_display",
            "registered_by_username", "created_at",
        ]
        read_only_fields = fields


class EvidenceItemDetailSerializer(serializers.ModelSerializer):
    category_display          = serializers.CharField(source="get_category_display",          read_only=True)
    procedural_status_display = serializers.CharField(source="get_procedural_status_display", read_only=True)
    party_relying_display     = serializers.CharField(source="get_party_relying_display",     read_only=True)
    review_status_display     = serializers.CharField(source="get_review_status_display",     read_only=True)
    registered_by_username    = serializers.CharField(source="registered_by.username",        read_only=True)
    reviewed_by_username      = serializers.CharField(source="reviewed_by.username",          read_only=True)
    custody_events            = ChainOfCustodyEventSerializer(many=True, read_only=True)
    integrity_records         = EvidenceIntegrityRecordSerializer(many=True, read_only=True)
    ai_summary_label          = serializers.SerializerMethodField()

    class Meta:
        model  = EvidenceItem
        fields = [
            "id", "case", "evidence_ref",
            "category", "category_display",
            "description",
            "source_description", "collected_by", "collection_date", "collection_location",
            "document",
            "procedural_status", "procedural_status_display",
            "party_relying", "party_relying_display",
            "related_issue_ids",
            "supporting_arguments", "opposing_arguments",
            # AI summary — always carry the label
            "ai_summary", "ai_summary_label",
            "ai_summary_model", "ai_summary_generated_at",
            "review_status", "review_status_display",
            "reviewed_by", "reviewed_by_username", "reviewed_at", "reviewer_notes",
            "registered_by_username",
            "created_at", "updated_at",
            "custody_events", "integrity_records",
        ]
        read_only_fields = [
            "id", "registered_by_username", "reviewed_by_username",
            "created_at", "updated_at",
        ]

    def get_ai_summary_label(self, obj) -> str:
        return (
            "AI-GENERATED — This summary is NOT a court finding. "
            "Do not treat as proof of authenticity or admissibility."
        )


class EvidenceItemCreateSerializer(serializers.ModelSerializer):
    class Meta:
        model  = EvidenceItem
        fields = [
            "case", "evidence_ref", "category", "description",
            "source_description", "collected_by", "collection_date",
            "collection_location", "document",
            "procedural_status", "party_relying",
            "related_issue_ids",
            "supporting_arguments", "opposing_arguments",
        ]

    def validate(self, attrs):
        # Prevent duplicate evidence_ref within the same case
        case = attrs.get("case")
        ref  = attrs.get("evidence_ref", "")
        qs   = EvidenceItem.objects.filter(case=case, evidence_ref=ref)
        if self.instance:
            qs = qs.exclude(pk=self.instance.pk)
        if qs.exists():
            raise serializers.ValidationError(
                {"evidence_ref": f"Evidence ref '{ref}' already exists for this case."}
            )
        return attrs
