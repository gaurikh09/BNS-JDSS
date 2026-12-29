"""analysis URL configuration."""

from django.urls import path
from .views import (
    AnalysisDiffView,
    AnalysisFindingListView,
    AnalysisLatestView,
    CaseAnalysisDetailView,
    CaseAnalysisListView,
    ReviewFindingView,
    RunAnalysisView,
)

urlpatterns = [
    path("run/",                                            RunAnalysisView.as_view(),         name="analysis-run"),
    path("latest/",                                         AnalysisLatestView.as_view(),       name="analysis-latest"),
    path("",                                                CaseAnalysisListView.as_view(),     name="analysis-list"),
    path("<uuid:pk>/",                                      CaseAnalysisDetailView.as_view(),   name="analysis-detail"),
    path("<uuid:analysis_id>/findings/",                    AnalysisFindingListView.as_view(),  name="analysis-findings"),
    path("<uuid:analysis_id>/findings/<uuid:pk>/review/",   ReviewFindingView.as_view(),        name="finding-review"),
    path("<uuid:analysis_id>/diff/",                        AnalysisDiffView.as_view(),         name="analysis-diff"),
]
