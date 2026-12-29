from django.contrib import admin
from .models import DecisionSupportReport, ReportSection


class SectionInline(admin.TabularInline):
    model  = ReportSection
    extra  = 0
    fields = ["section_number", "section_title", "status", "reviewed_at"]
    readonly_fields = ["section_number", "section_title", "created_at"]
    show_change_link = True


@admin.register(DecisionSupportReport)
class ReportAdmin(admin.ModelAdmin):
    list_display  = ["case", "version", "status", "stage_at_report",
                     "generated_at", "reviewed_by"]
    list_filter   = ["status"]
    search_fields = ["case__case_number", "report_title"]
    readonly_fields = ["id", "generated_at", "ai_disclaimer"]
    inlines       = [SectionInline]


@admin.register(ReportSection)
class ReportSectionAdmin(admin.ModelAdmin):
    list_display  = ["report", "section_number", "section_title", "status"]
    list_filter   = ["status"]
    readonly_fields = ["id", "original_content", "created_at"]
