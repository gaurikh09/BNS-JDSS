from django.contrib import admin
from .models import AnalysisFinding, CaseAnalysis


class FindingInline(admin.TabularInline):
    model  = AnalysisFinding
    extra  = 0
    fields = ["finding_type", "sequence", "heading", "confidence", "review_status"]
    readonly_fields = ["created_at"]
    show_change_link = True


@admin.register(CaseAnalysis)
class CaseAnalysisAdmin(admin.ModelAdmin):
    list_display  = ["case", "version", "trigger", "status",
                     "llm_model", "sections_retrieved", "created_at"]
    list_filter   = ["status", "trigger"]
    search_fields = ["case__case_number"]
    readonly_fields = ["id", "created_at", "started_at", "completed_at"]
    inlines       = [FindingInline]


@admin.register(AnalysisFinding)
class AnalysisFindingAdmin(admin.ModelAdmin):
    list_display  = ["analysis", "finding_type", "sequence", "heading", "review_status"]
    list_filter   = ["finding_type", "review_status"]
    readonly_fields = ["id", "created_at"]

    @admin.action(description="Accept selected findings")
    def accept_findings(self, request, queryset):
        queryset.update(review_status="ACCEPTED")
