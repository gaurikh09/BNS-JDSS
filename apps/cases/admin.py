from django.contrib import admin

from .models import Case, CaseParty, DisputedIssue, ProceduralEvent


class CasePartyInline(admin.TabularInline):
    model = CaseParty
    extra = 1


class ProceduralEventInline(admin.TabularInline):
    model = ProceduralEvent
    extra = 0
    readonly_fields = ["created_at"]


@admin.register(Case)
class CaseAdmin(admin.ModelAdmin):
    list_display = ["case_number", "title", "category", "stage", "is_synthetic", "created_at"]
    list_filter = ["category", "stage", "is_synthetic", "jurisdiction_state"]
    search_fields = ["case_number", "title", "incident_summary"]
    readonly_fields = ["id", "created_at", "updated_at"]
    inlines = [CasePartyInline, ProceduralEventInline]


@admin.register(DisputedIssue)
class DisputedIssueAdmin(admin.ModelAdmin):
    list_display = ["case", "issue_type", "status", "version", "ai_identified"]
    list_filter = ["issue_type", "status", "ai_identified"]
