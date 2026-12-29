"""
documents.serializers
──────────────────────
"""

from rest_framework import serializers

from .models import CaseDocument, DocumentPage, ExtractionCorrection


class DocumentPageSerializer(serializers.ModelSerializer):
    class Meta:
        model = DocumentPage
        fields = [
            "id",
            "page_number",
            "raw_text",
            "char_count",
            "extraction_confidence",
            "has_text",
            "error_notes",
            "extracted_at",
        ]
        read_only_fields = fields


class ExtractionCorrectionSerializer(serializers.ModelSerializer):
    corrected_by_username = serializers.CharField(
        source="corrected_by.username", read_only=True
    )

    class Meta:
        model = ExtractionCorrection
        fields = [
            "id",
            "original_text",
            "corrected_text",
            "correction_reason",
            "corrected_by",
            "corrected_by_username",
            "corrected_at",
        ]
        read_only_fields = ["id", "original_text", "corrected_by", "corrected_at"]


class CaseDocumentListSerializer(serializers.ModelSerializer):
    """Lightweight listing — no page text."""

    document_type_display = serializers.CharField(
        source="get_document_type_display", read_only=True
    )
    extraction_status_display = serializers.CharField(
        source="get_extraction_status_display", read_only=True
    )
    uploader_username = serializers.CharField(source="uploader.username", read_only=True)

    class Meta:
        model = CaseDocument
        fields = [
            "id",
            "case",
            "document_type",
            "document_type_display",
            "title",
            "original_filename",
            "mime_type",
            "sha256_hash",
            "file_size_bytes",
            "extraction_status",
            "extraction_status_display",
            "page_count",
            "injection_check",
            "type_confirmed_by_human",
            "uploader_username",
            "uploaded_at",
            "document_date",
        ]
        read_only_fields = fields


class CaseDocumentDetailSerializer(serializers.ModelSerializer):
    """Full detail including pages summary."""

    document_type_display = serializers.CharField(
        source="get_document_type_display", read_only=True
    )
    extraction_status_display = serializers.CharField(
        source="get_extraction_status_display", read_only=True
    )
    uploader_username = serializers.CharField(source="uploader.username", read_only=True)
    pages = DocumentPageSerializer(many=True, read_only=True)

    class Meta:
        model = CaseDocument
        fields = [
            "id",
            "case",
            "document_type",
            "document_type_display",
            "title",
            "original_filename",
            "mime_type",
            "sha256_hash",
            "file_size_bytes",
            "extraction_status",
            "extraction_status_display",
            "page_count",
            "extraction_error",
            "injection_check",
            "predicted_type",
            "type_confirmed_by_human",
            "uploader_username",
            "uploaded_at",
            "document_date",
            "source_description",
            "pages",
        ]
        read_only_fields = fields


class DocumentUploadSerializer(serializers.ModelSerializer):
    """Accepts a multipart/form-data upload."""

    file = serializers.FileField(required=True)

    class Meta:
        model = CaseDocument
        fields = [
            "case",
            "document_type",
            "title",
            "file",
            "document_date",
            "source_description",
        ]

    def validate_file(self, value):
        allowed_mimes = {
            "application/pdf",
            "application/vnd.openxmlformats-officedocument.wordprocessingml.document",
            "application/msword",
            "text/plain",
        }
        # Check by extension as fallback (content-type from client is not trusted)
        name_lower = value.name.lower()
        if not (
            name_lower.endswith(".pdf")
            or name_lower.endswith(".docx")
            or name_lower.endswith(".doc")
            or name_lower.endswith(".txt")
        ):
            raise serializers.ValidationError(
                "Only PDF, DOCX, DOC, and TXT files are accepted."
            )
        max_size = 50 * 1024 * 1024  # 50 MB
        if value.size > max_size:
            raise serializers.ValidationError("File size must not exceed 50 MB.")
        return value
