from django.contrib import admin
from .models import Claim, ContradictionFlag, LegalCitation, Submission


class ClaimInline(admin.TabularInline):
    model  = Claim
    extra  = 0
    fields = ["claim_type", "is_allegation", "ai_extracted", "human_verified"]
    readonly_fields = ["created_at"]
    show_change_link = True


class CitationInline(admin.TabularInline):
    model  = LegalCitation
    extra  = 0
    fields = ["act_code", "section_number", "verification_status", "ai_extracted"]
    readonly_fields = ["created_at"]


@admin.register(Submission)
class SubmissionAdmin(admin.ModelAdmin):
    list_display  = ["title", "case", "party", "submission_type",
                     "version", "extraction_done", "filed_date"]
    list_filter   = ["party", "submission_type", "extraction_done"]
    search_fields = ["title", "case__case_number"]
    readonly_fields = ["id", "created_at", "updated_at"]
    inlines       = [ClaimInline, CitationInline]


@admin.register(Claim)
class ClaimAdmin(admin.ModelAdmin):
    list_display  = ["__str__", "claim_type", "is_allegation", "ai_extracted", "human_verified"]
    list_filter   = ["claim_type", "is_allegation", "ai_extracted", "human_verified"]
    search_fields = ["claim_text", "submission__case__case_number"]

    @admin.action(description="Mark selected claims as Human Verified")
    def mark_verified(self, request, queryset):
        queryset.update(human_verified=True)


@admin.register(ContradictionFlag)
class ContradictionFlagAdmin(admin.ModelAdmin):
    list_display  = ["case", "severity", "status", "detected_at"]
    list_filter   = ["severity", "status"]
    readonly_fields = ["id", "detected_at"]
