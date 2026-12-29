from django.contrib import admin
from .models import (
    ContradictionExample, EvidenceClaimRelationship,
    LegalNERAnnotation, RetrievalBenchmarkItem,
)


@admin.register(LegalNERAnnotation)
class LegalNERAdmin(admin.ModelAdmin):
    list_display  = ["document_id", "label", "start_char", "reviewer_status", "split"]
    list_filter   = ["label", "reviewer_status", "split"]
    search_fields = ["text_span", "document_id"]


@admin.register(EvidenceClaimRelationship)
class EvidenceClaimAdmin(admin.ModelAdmin):
    list_display  = ["case_id", "relationship_label", "reviewer_status", "split"]
    list_filter   = ["relationship_label", "reviewer_status", "split"]


@admin.register(ContradictionExample)
class ContradictionAdmin(admin.ModelAdmin):
    list_display  = ["relationship_label", "is_ai_generated", "reviewer_status", "split"]
    list_filter   = ["relationship_label", "reviewer_status", "is_ai_generated", "split"]


@admin.register(RetrievalBenchmarkItem)
class RetrievalBenchmarkAdmin(admin.ModelAdmin):
    list_display  = ["query_id", "query_type", "reviewer_status"]
    list_filter   = ["query_type", "reviewer_status"]
    search_fields = ["query_id", "user_query"]
