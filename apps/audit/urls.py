"""audit URL configuration."""

from django.urls import path
from .views import (
    AuditEventDetailView,
    AuditEventListView,
    AuditForObjectView,
    AuditStatsView,
)

urlpatterns = [
    path("",                           AuditEventListView.as_view(),   name="audit-list"),
    path("stats/",                     AuditStatsView.as_view(),       name="audit-stats"),
    path("object/<str:table_name>/<str:object_id>/", AuditForObjectView.as_view(), name="audit-object"),
    path("<uuid:pk>/",                  AuditEventDetailView.as_view(), name="audit-detail"),
]
