"""datasets.serializers"""

from rest_framework import serializers
from .models import (
    ContradictionExample, EvidenceClaimRelationship,
    LegalNERAnnotation, RetrievalBenchmarkItem,
)


class LegalNERAnnotationSerializer(serializers.ModelSerializer):
    label_display    = serializers.CharField(source="get_label_display",         read_only=True)
    reviewer_status_display = serializers.CharField(source="get_reviewer_status_display", read_only=True)
    split_display    = serializers.CharField(source="get_split_display",         read_only=True)

    class Meta:
        model  = LegalNERAnnotation
        fields = [
            "id", "document_id", "source_type",
            "start_char", "end_char", "text_span",
            "label", "label_display",
            "ai_suggested_label", "suggestion_source",
            "annotation", "annotation_version",
            "reviewer_status", "reviewer_status_display",
            "reviewed_by", "reviewed_at",
            "split", "split_display",
            "created_at", "updated_at",
        ]
        read_only_fields = ["id", "created_at", "updated_at", "ai_suggested_label",
                            "suggestion_source", "reviewed_by", "reviewed_at"]

    def validate(self, attrs):
        start = attrs.get("start_char", getattr(self.instance, "start_char", None))
        end = attrs.get("end_char", getattr(self.instance, "end_char", None))
        if start is not None and end is not None and (start < 0 or end <= start):
            raise serializers.ValidationError("end_char must be greater than start_char (both >= 0).")
        return attrs


class EvidenceClaimRelationshipSerializer(serializers.ModelSerializer):
    relationship_label_display = serializers.CharField(source="get_relationship_label_display", read_only=True)
    reviewer_status_display     = serializers.CharField(source="get_reviewer_status_display", read_only=True)
    split_display               = serializers.CharField(source="get_split_display", read_only=True)

    class Meta:
        model  = EvidenceClaimRelationship
        fields = [
            "id", "case_id", "claim_id", "evidence_id",
            "source_document_id", "passage_reference", "page_reference",
            "relationship_label", "relationship_label_display",
            "annotation_rationale",
            "reviewer_status", "reviewer_status_display",
            "reviewed_by", "reviewed_at",
            "split", "split_display",
            "created_at",
        ]
        read_only_fields = ["id", "created_at"]


class ContradictionExampleSerializer(serializers.ModelSerializer):
    relationship_label_display = serializers.CharField(source="get_relationship_label_display", read_only=True)
    reviewer_status_display     = serializers.CharField(source="get_reviewer_status_display", read_only=True)
    split_display               = serializers.CharField(source="get_split_display", read_only=True)

    class Meta:
        model  = ContradictionExample
        fields = [
            "id", "case_id",
            "text_a", "text_b", "source_a", "source_b",
            "passage_ref_a", "passage_ref_b",
            "relationship_label", "relationship_label_display", "ai_relationship_label",
            "explanation", "is_ai_generated",
            "reviewer_status", "reviewer_status_display",
            "reviewed_by", "reviewed_at",
            "split", "split_display",
            "created_at",
        ]
        # The AI's own label and the review stamp are set by the server only
        read_only_fields = ["id", "created_at", "ai_relationship_label",
                            "is_ai_generated", "reviewed_by", "reviewed_at"]


class RetrievalBenchmarkItemSerializer(serializers.ModelSerializer):
    query_type_display       = serializers.CharField(source="get_query_type_display", read_only=True)
    reviewer_status_display  = serializers.CharField(source="get_reviewer_status_display", read_only=True)

    class Meta:
        model  = RetrievalBenchmarkItem
        fields = [
            "id", "query_id", "user_query", "case_context",
            "relevant_source_ids", "relevant_passage_ids",
            "query_type", "query_type_display",
            "source_version", "reviewer_notes",
            "reviewer_status", "reviewer_status_display",
            "reviewed_by", "created_at",
        ]
        read_only_fields = ["id", "created_at"]
