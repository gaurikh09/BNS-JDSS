"""
audit.views
────────────
Read-only audit log API endpoints.

The audit log is strictly append-only. These endpoints never allow
creating, updating, or deleting audit events via the API.
"""

from rest_framework import generics, filters
from rest_framework.permissions import IsAuthenticated
from rest_framework.views import APIView
from rest_framework.response import Response

from apps.accounts.permissions import IsAdminRole

from .models import AuditEvent
from .serializers import AuditEventSerializer


class AuditEventListView(generics.ListAPIView):
    """
    GET /api/audit/?table=cases_case&action=CREATE&limit=50
    List audit events. Admin-only.

    Supports filtering by:
      - table_name  (e.g. cases_case, documents_casedocument)
      - action      (CREATE / UPDATE / DELETE)
      - object_id   (specific object)
      - actor       (user ID)

    Results are ordered newest-first.
    """
    serializer_class   = AuditEventSerializer
    permission_classes = [IsAuthenticated, IsAdminRole]
    pagination_class    = None  # return all by default; client filters

    def get_queryset(self):
        qs = AuditEvent.objects.select_related("actor")
        table = self.request.query_params.get("table")
        if table:
            qs = qs.filter(table_name=table)
        action = self.request.query_params.get("action")
        if action:
            qs = qs.filter(action=action.upper())
        obj_id = self.request.query_params.get("object_id")
        if obj_id:
            qs = qs.filter(object_id=obj_id)
        actor = self.request.query_params.get("actor")
        if actor:
            qs = qs.filter(actor_id=actor)
        # Order BEFORE slicing to avoid "Cannot reorder after slice"
        return qs.order_by("-created_at")[:500]


class AuditEventDetailView(generics.RetrieveAPIView):
    """GET /api/audit/<uuid>/ — single event detail."""
    queryset           = AuditEvent.objects.select_related("actor")
    serializer_class   = AuditEventSerializer
    permission_classes = [IsAuthenticated, IsAdminRole]


class AuditStatsView(APIView):
    """
    GET /api/audit/stats/
    Returns aggregate counts for the audit log dashboard.
    Admin-only.
    """
    permission_classes = [IsAuthenticated, IsAdminRole]

    def get(self, request):
        from django.db.models import Count, Q

        total       = AuditEvent.objects.count()
        by_action   = dict(
            AuditEvent.objects.values_list("action")
            .annotate(n=Count("id"))
            .values_list("action", "n")
        )
        by_table = list(
            AuditEvent.objects.values("table_name")
            .annotate(n=Count("id"))
            .order_by("-n")[:10]
        )
        recent_24h = AuditEvent.objects.filter(
            created_at__gte=__import__("django.utils.timezone", fromlist=["now"]).now()
            - __import__("datetime", fromlist=["timedelta"]).timedelta(hours=24)
        ).count()

        return Response({
            "total_events":   total,
            "by_action":      by_action,
            "by_table_top10": by_table,
            "recent_24h":     recent_24h,
        })


class AuditForObjectView(APIView):
    """
    GET /api/audit/object/<table_name>/<object_id>/
    Returns all audit events for a specific object — the version history.
    Admin-only.
    """
    permission_classes = [IsAuthenticated, IsAdminRole]

    def get(self, request, table_name, object_id):
        events = AuditEvent.objects.filter(
            table_name=table_name, object_id=object_id
        ).order_by("created_at")
        return Response({
            "table_name": table_name,
            "object_id":  object_id,
            "total":      events.count(),
            "events":     AuditEventSerializer(events, many=True).data,
        })
