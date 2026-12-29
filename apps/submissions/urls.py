"""submissions URL configuration."""

from django.urls import path
from .views import (
    CitationListView,
    ClaimDetailView,
    ClaimListView,
    ContradictionListView,
    ReanalyseSubmissionView,
    ResolveContradictionView,
    SubmissionComparisonView,
    SubmissionDetailView,
    SubmissionListCreateView,
)

urlpatterns = [
    # Submissions
    path("",                                         SubmissionListCreateView.as_view(),  name="submission-list-create"),
    path("<uuid:pk>/",                               SubmissionDetailView.as_view(),      name="submission-detail"),
    path("<uuid:pk>/analyse/",                       ReanalyseSubmissionView.as_view(),   name="submission-analyse"),
    # Claims
    path("<uuid:submission_id>/claims/",             ClaimListView.as_view(),             name="submission-claims"),
    path("<uuid:submission_id>/claims/<uuid:pk>/",   ClaimDetailView.as_view(),           name="claim-detail"),
    # Citations
    path("<uuid:submission_id>/citations/",          CitationListView.as_view(),          name="submission-citations"),
    # Contradictions
    path("contradictions/",                          ContradictionListView.as_view(),     name="contradiction-list"),
    path("contradictions/<uuid:pk>/resolve/",        ResolveContradictionView.as_view(),  name="contradiction-resolve"),
    # Comparison
    path("compare/",                                 SubmissionComparisonView.as_view(),  name="submission-compare"),
]
