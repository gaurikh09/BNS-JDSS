from django.contrib import admin
from .models import Act, Amendment, Judgment, Section

HINDI_READONLY = [
    "title_hi", "text_hi", "hindi_status", "hindi_reason", "hindi_source",
    "hindi_extraction_method", "hindi_ocr_confidence", "hindi_content_hash", "hindi_imported_at",
]


class SectionInline(admin.TabularInline):
    model = Section
    extra = 0
    fields = ["section_number", "heading", "verification_status", "indexed"]
    readonly_fields = ["indexed"]
    show_change_link = True


class AmendmentInline(admin.TabularInline):
    model = Amendment
    extra = 0
    readonly_fields = ["created_at"]


@admin.register(Act)
class ActAdmin(admin.ModelAdmin):
    list_display  = ["code", "full_name", "year", "commencement_date", "source_url"]
    search_fields = ["code", "full_name"]
    inlines       = [SectionInline]


@admin.register(Section)
class SectionAdmin(admin.ModelAdmin):
    list_display  = [
        "section_number", "act", "heading", "verification_status",
        "bailable", "cognizable", "indexed",
    ]
    list_filter   = ["act__code", "verification_status", "bailable", "cognizable", "indexed",
                     "hindi_status"]
    search_fields = ["section_number", "heading", "statutory_text"]
    # Hindi fields are written only by `manage.py import_hindi_sections`
    readonly_fields = ["created_at", "updated_at", *HINDI_READONLY]
    inlines       = [AmendmentInline]

    actions = ["mark_human_reviewed", "mark_unverified"]

    @admin.action(description="Mark selected sections as Human Reviewed")
    def mark_human_reviewed(self, request, queryset):
        from django.utils import timezone
        queryset.update(
            verification_status="HUMAN_REVIEWED",
            verified_at=timezone.now(),
            verified_by=request.user.username,
        )

    @admin.action(description="Mark selected sections as Unverified")
    def mark_unverified(self, request, queryset):
        queryset.update(verification_status="UNVERIFIED")


@admin.register(Judgment)
class JudgmentAdmin(admin.ModelAdmin):
    list_display  = ["case_title", "court", "judgment_date", "citation", "verification_status"]
    list_filter   = ["verification_status", "court"]
    search_fields = ["case_title", "citation", "relevant_passage"]
    readonly_fields = ["created_at", "updated_at"]
    filter_horizontal = ["related_sections"]
