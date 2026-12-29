"""audit.serializers"""

from rest_framework import serializers
from .models import AuditEvent


class AuditEventSerializer(serializers.ModelSerializer):
    action_display  = serializers.CharField(source="get_action_display", read_only=True)
    actor_name      = serializers.CharField(source="actor.username", read_only=True)

    class Meta:
        model  = AuditEvent
        fields = [
            "id", "table_name", "object_id", "object_repr",
            "action", "action_display",
            "actor", "actor_name",
            "diff", "reason",
            "created_at",
        ]
        read_only_fields = fields
