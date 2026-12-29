"""cases URL configuration."""

from django.urls import path

from .views import (
    CaseCounselView,
    CaseDetailView,
    CaseListCreateView,
    CaseSimilarView,
    CaseTimelineView,
    CasePartyListCreateView,
    DisputedIssueListCreateView,
    ProceduralEventListCreateView,
)

urlpatterns = [
    path("", CaseListCreateView.as_view(), name="case-list-create"),
    path("<uuid:id>/", CaseDetailView.as_view(), name="case-detail"),
    path("<uuid:case_id>/parties/", CasePartyListCreateView.as_view(), name="case-parties"),
    path("<uuid:case_id>/events/", ProceduralEventListCreateView.as_view(), name="case-events"),
    path("<uuid:case_id>/issues/", DisputedIssueListCreateView.as_view(), name="case-issues"),
    path("<uuid:case_id>/counsel/", CaseCounselView.as_view(), name="case-counsel"),
    path("<uuid:case_id>/similar/", CaseSimilarView.as_view(), name="case-similar"),
    path("<uuid:case_id>/timeline/", CaseTimelineView.as_view(), name="case-timeline"),
]
