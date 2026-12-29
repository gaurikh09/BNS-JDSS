"""legal_sources URL configuration."""

from django.urls import path
from .views import (
    ActDetailView,
    ActListView,
    JudgmentDetailView,
    JudgmentListView,
    LegalSearchView,
    LegalStatsView,
    SectionDetailView,
    SectionListView,
)

urlpatterns = [
    path("acts/",                   ActListView.as_view(),       name="act-list"),
    path("acts/<int:pk>/",          ActDetailView.as_view(),     name="act-detail"),
    path("sections/",               SectionListView.as_view(),   name="section-list"),
    path("sections/<int:pk>/",      SectionDetailView.as_view(), name="section-detail"),
    path("judgments/",              JudgmentListView.as_view(),  name="judgment-list"),
    path("judgments/<int:pk>/",     JudgmentDetailView.as_view(),name="judgment-detail"),
    path("search/",                 LegalSearchView.as_view(),   name="legal-search"),
    path("stats/",                  LegalStatsView.as_view(),    name="legal-stats"),
]
