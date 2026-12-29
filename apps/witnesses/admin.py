from django.contrib import admin
from .models import StatementInconsistency, Witness, WitnessStatement


class StatementInline(admin.TabularInline):
    model  = WitnessStatement
    extra  = 0
    fields = ["examination_type", "version_number", "statement_date", "recorded_by"]
    readonly_fields = ["version_number", "created_at"]
    show_change_link = True


@admin.register(Witness)
class WitnessAdmin(admin.ModelAdmin):
    list_display  = ["name", "case", "role", "party_alignment", "is_protected", "created_at"]
    list_filter   = ["role", "party_alignment", "is_protected"]
    search_fields = ["name", "alias", "case__case_number"]
    readonly_fields = ["id", "created_at", "updated_at"]
    inlines       = [StatementInline]


@admin.register(WitnessStatement)
class WitnessStatementAdmin(admin.ModelAdmin):
    list_display  = ["witness", "examination_type", "version_number", "statement_date"]
    list_filter   = ["examination_type"]
    search_fields = ["witness__name", "statement_text"]
    readonly_fields = ["id", "version_number", "created_at", "updated_at"]


@admin.register(StatementInconsistency)
class StatementInconsistencyAdmin(admin.ModelAdmin):
    list_display  = ["witness", "severity_hint", "resolution", "detected_at"]
    list_filter   = ["severity_hint", "resolution"]
    readonly_fields = ["id", "detected_at"]
    actions       = ["mark_immaterial"]

    @admin.action(description="Mark selected inconsistencies as Immaterial")
    def mark_immaterial(self, request, queryset):
        from django.utils import timezone
        queryset.update(
            resolution="IMMATERIAL",
            resolved_by=request.user,
            resolved_at=timezone.now(),
        )
