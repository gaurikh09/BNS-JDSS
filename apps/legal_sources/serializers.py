"""
legal_sources.serializers
──────────────────────────
"""

from rest_framework import serializers

from .models import Act, Amendment, Judgment, Section, VerificationStatus


class ActSerializer(serializers.ModelSerializer):
    code_display = serializers.CharField(source="get_code_display", read_only=True)
    section_count = serializers.SerializerMethodField()

    class Meta:
        model = Act
        fields = [
            "id", "code", "code_display", "full_name", "year", "description",
            "commencement_date", "commencement_notification",
            "source_url", "access_date", "document_version",
            "section_count", "created_at", "updated_at",
        ]
        read_only_fields = ["id", "created_at", "updated_at"]

    def get_section_count(self, obj) -> int:
        return obj.sections.count()


class AmendmentSerializer(serializers.ModelSerializer):
    class Meta:
        model = Amendment
        fields = [
            "id", "section", "description", "amended_text",
            "effective_date", "notification_no", "source_url", "created_at",
        ]
        read_only_fields = ["id", "created_at"]


class SectionListSerializer(serializers.ModelSerializer):
    """Lightweight — no full statutory text for list views."""
    act_code = serializers.CharField(source="act.code", read_only=True)
    act_name = serializers.CharField(source="act.full_name", read_only=True)
    verification_status_display = serializers.CharField(
        source="get_verification_status_display", read_only=True
    )

    class Meta:
        model = Section
        fields = [
            "id", "act", "act_code", "act_name",
            "section_number", "heading",
            "punishment", "bailable", "cognizable",
            "replaces_ipc_section",
            "verification_status", "verification_status_display",
            "indexed", "created_at",
            # Official Hindi text (additive)
            "title_hi", "hindi_status",
        ]
        read_only_fields = fields

    def to_representation(self, instance):
        data = super().to_representation(instance)
        if not instance.hindi_display_ok:
            data["title_hi"] = ""
        return data


HINDI_NOTE = (
    "Hindi text is the official Gazette text for reference, extracted automatically "
    "and checked by automated rules. The English text is authoritative for this "
    "application's analysis."
)


class SectionDetailSerializer(serializers.ModelSerializer):
    """Full detail including statutory text and AI explanation (labelled)."""
    act_code = serializers.CharField(source="act.code", read_only=True)
    act_name = serializers.CharField(source="act.full_name", read_only=True)
    full_reference = serializers.CharField(read_only=True)
    is_authoritative = serializers.BooleanField(read_only=True)
    verification_status_display = serializers.CharField(
        source="get_verification_status_display", read_only=True
    )
    amendments = AmendmentSerializer(many=True, read_only=True)

    # Explicit label so consumers know this is AI-generated
    plain_explanation_label = serializers.SerializerMethodField()
    hindi_status_display = serializers.CharField(source="get_hindi_status_display", read_only=True)
    hindi_note = serializers.SerializerMethodField()

    class Meta:
        model = Section
        fields = [
            "id", "act", "act_code", "act_name",
            "section_number", "heading",
            "statutory_text",
            # AI-generated explanation — always labelled
            "plain_explanation", "plain_explanation_label",
            "explanation_generated_by",
            "ingredients", "exceptions",
            "punishment", "bailable", "cognizable",
            "replaces_ipc_section",
            "full_reference", "is_authoritative",
            "source_url", "access_date",
            "verification_status", "verification_status_display",
            "verified_by", "verified_at",
            "indexed",
            "amendments",
            "created_at", "updated_at",
            # Official Hindi text (additive). Empty unless hindi_status is verified.
            "title_hi", "text_hi", "hindi_status", "hindi_status_display",
            "hindi_source", "hindi_extraction_method", "hindi_note",
        ]
        read_only_fields = fields

    def get_hindi_note(self, obj) -> str:
        return HINDI_NOTE if obj.hindi_display_ok else ""

    def to_representation(self, instance):
        data = super().to_representation(instance)
        if not instance.hindi_display_ok:
            for key in ("title_hi", "text_hi", "hindi_source", "hindi_extraction_method"):
                data[key] = ""
        return data

    def get_plain_explanation_label(self, obj) -> str:
        return (
            "AI-GENERATED — This explanation is not the statutory text. "
            "Always refer to statutory_text for the authoritative wording."
        )


class SectionWriteSerializer(serializers.ModelSerializer):
    """Used by the ingestion script for creating/updating sections."""

    class Meta:
        model = Section
        fields = [
            "act", "section_number", "heading", "statutory_text",
            "plain_explanation", "explanation_generated_by",
            "ingredients", "exceptions", "punishment",
            "bailable", "cognizable", "replaces_ipc_section",
            "source_url", "access_date",
            "verification_status",
        ]


class JudgmentListSerializer(serializers.ModelSerializer):
    verification_status_display = serializers.CharField(
        source="get_verification_status_display", read_only=True
    )

    class Meta:
        model = Judgment
        fields = [
            "id", "court", "case_title", "citation", "judgment_date",
            "legal_proposition",
            "verification_status", "verification_status_display",
            "indexed", "created_at",
        ]
        read_only_fields = fields


class JudgmentDetailSerializer(serializers.ModelSerializer):
    verification_status_display = serializers.CharField(
        source="get_verification_status_display", read_only=True
    )
    related_sections = SectionListSerializer(many=True, read_only=True)

    class Meta:
        model = Judgment
        fields = [
            "id", "court", "case_title", "citation", "judgment_date",
            "relevant_passage", "legal_proposition", "procedural_context",
            "related_sections",
            "source_url", "access_date",
            "verification_status", "verification_status_display",
            "precedential_note",
            "indexed", "created_at", "updated_at",
        ]
        read_only_fields = fields


class LegalSearchResultSerializer(serializers.Serializer):
    """
    Serializer for hybrid retrieval results.
    Each result carries source metadata so the caller can verify it.
    """
    result_type    = serializers.ChoiceField(choices=["section", "judgment"])
    object_id      = serializers.IntegerField()
    act_code       = serializers.CharField(allow_blank=True)
    reference      = serializers.CharField()
    heading        = serializers.CharField(allow_blank=True)
    snippet        = serializers.CharField(
        help_text="Relevant excerpt from the statutory text or judgment passage."
    )
    source_url     = serializers.URLField(allow_blank=True)
    verification_status = serializers.CharField()
    is_authoritative    = serializers.BooleanField()
    bm25_score     = serializers.FloatField(allow_null=True)
    vector_score   = serializers.FloatField(allow_null=True)
    combined_score = serializers.FloatField()
    # Official Hindi text, present only for sections with verified Hindi
    title_hi       = serializers.CharField(allow_blank=True, required=False)
    snippet_hi     = serializers.CharField(allow_blank=True, required=False)
    hindi_status   = serializers.CharField(required=False)
