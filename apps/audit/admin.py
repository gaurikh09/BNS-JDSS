from django.contrib import admin
from .models import AuditEvent


@admin.register(AuditEvent)
class AuditEventAdmin(admin.ModelAdmin):
    list_display  = ["created_at", "action", "table_name", "object_repr", "actor"]
    list_filter   = ["action", "table_name"]
    search_fields = ["object_id", "object_repr", "table_name"]
    readonly_fields = ["id", "created_at", "table_name", "object_id",
                       "object_repr", "action", "actor", "diff", "reason"]

    # Prevent add/delete/change via admin
    def has_add_permission(self, request):
        return False

    def has_delete_permission(self, request, obj=None):
        return False

    def has_change_permission(self, request, obj=None):
        return False
