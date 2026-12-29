"""reviews URL configuration."""

from django.urls import path
from .views import (
    AddReviewActionView,
    CompleteSessionView,
    ReviewFindingListView,
    SessionDetailView,
    SessionListView,
    SessionStatsView,
    StartSessionView,
)

urlpatterns = [
    path("sessions/start/",                            StartSessionView.as_view(),     name="review-session-start"),
    path("sessions/",                                   SessionListView.as_view(),      name="review-session-list"),
    path("sessions/<uuid:pk>/",                        SessionDetailView.as_view(),    name="review-session-detail"),
    path("sessions/<uuid:session_id>/actions/",         AddReviewActionView.as_view(),  name="review-action-add"),
    path("sessions/<uuid:session_id>/complete/",       CompleteSessionView.as_view(),  name="review-session-complete"),
    path("sessions/<uuid:session_id>/stats/",           SessionStatsView.as_view(),     name="review-session-stats"),
    path("actions/",                                    ReviewFindingListView.as_view(),name="review-action-list"),
]
