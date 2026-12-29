from django.contrib import admin
from .models import ChainOfCustodyEvent, EvidenceIntegrityRecord, EvidenceItem


class CustodyEventInline(admin.TabularInline):
    model = ChainOfCustodyEvent
    extra = 0
    readonly_fields = ["created_at"]


class IntegrityInline(admin.TabularInline):
    model = EvidenceIntegrityRecord
    extra = 0
    readonly_fields = ["recorded_at"]


@admin.register(EvidenceItem)
class EvidenceItemAdmin(admin.ModelAdmin):
    list_display  = ["evidence_ref", "case", "category", "procedural_status",
                     "party_relying", "review_status", "created_at"]
    list_filter   = ["category", "procedural_status", "party_relying", "review_status"]
    search_fields = ["evidence_ref", "description", "case__case_number"]
    readonly_fields = ["id", "created_at", "updated_at"]
    inlines       = [CustodyEventInline, IntegrityInline]
