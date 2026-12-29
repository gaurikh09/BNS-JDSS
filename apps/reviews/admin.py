from django.contrib import admin
from .models import ReviewFinding, ReviewSession


class ReviewFindingInline(admin.TabularInline):
    model  = ReviewFinding
    extra  = 0
    fields = ["action", "original_text", "revised_text", "reason", "reviewed_at"]
    readonly_fields = ["reviewed_at"]


@admin.register(ReviewSession)
class ReviewSessionAdmin(admin.ModelAdmin):
    list_display  = ["case", "reviewer", "status", "started_at", "completed_at"]
    list_filter   = ["status"]
    search_fields = ["case__case_number", "reviewer__username"]
    readonly_fields = ["id", "started_at"]
    inlines       = [ReviewFindingInline]


@admin.register(ReviewFinding)
class ReviewFindingAdmin(admin.ModelAdmin):
    list_display  = ["session", "action", "reviewed_by", "reviewed_at"]
    list_filter   = ["action"]
    readonly_fields = ["id", "reviewed_at"]
