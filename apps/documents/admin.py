from django.contrib import admin

from .models import CaseDocument, DocumentPage, ExtractionCorrection


class DocumentPageInline(admin.TabularInline):
    model = DocumentPage
    extra = 0
    readonly_fields = ["page_number", "char_count", "has_text", "error_notes", "extracted_at"]
    fields = ["page_number", "has_text", "char_count", "error_notes"]


@admin.register(CaseDocument)
class CaseDocumentAdmin(admin.ModelAdmin):
    list_display = [
        "original_filename", "case", "document_type", "extraction_status",
        "page_count", "uploaded_at",
    ]
    list_filter = ["document_type", "extraction_status"]
    search_fields = ["original_filename", "title", "sha256_hash"]
    readonly_fields = ["id", "sha256_hash", "file_size_bytes", "uploaded_at"]
    inlines = [DocumentPageInline]


@admin.register(ExtractionCorrection)
class ExtractionCorrectionAdmin(admin.ModelAdmin):
    list_display = ["page", "corrected_by", "corrected_at"]
    readonly_fields = ["corrected_at"]
