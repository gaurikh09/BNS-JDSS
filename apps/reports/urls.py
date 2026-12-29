"""reports URL configuration."""

from django.urls import path
from .views import (
    FinaliseReportView,
    GenerateReportView,
    LatestReportView,
    RecordJudicialDecisionView,
    ReportDetailView,
    ReportDiffView,
    ReportHTMLExportView,
    ReportPDFExportView,
    ReportListView,
    ReportSectionReviewView,
)

urlpatterns = [
    path("generate/",                                          GenerateReportView.as_view(),          name="report-generate"),
    path("latest/",                                            LatestReportView.as_view(),             name="report-latest"),
    path("",                                                   ReportListView.as_view(),               name="report-list"),
    path("<uuid:pk>/",                                         ReportDetailView.as_view(),             name="report-detail"),
    path("<uuid:report_id>/sections/<int:section_number>/review/", ReportSectionReviewView.as_view(), name="report-section-review"),
    path("<uuid:report_id>/finalise/",                         FinaliseReportView.as_view(),           name="report-finalise"),
    path("<uuid:report_id>/judicial-decision/",                RecordJudicialDecisionView.as_view(),   name="report-judicial-decision"),
    path("<uuid:report_id>/export/html/",                      ReportHTMLExportView.as_view(),         name="report-export-html"),
    path("<uuid:report_id>/export/pdf/",                       ReportPDFExportView.as_view(),          name="report-export-pdf"),
    path("<uuid:report_id>/diff/",                             ReportDiffView.as_view(),               name="report-diff"),
]
