"""evidence URL configuration."""
from django.urls import path
from .views import (
    CustodyEventListCreateView,
    EvidenceDetailView,
    EvidenceListCreateView,
    EvidenceReviewView,
    IntegrityRecordListCreateView,
)

urlpatterns = [
    path("",                                      EvidenceListCreateView.as_view(),       name="evidence-list-create"),
    path("<uuid:pk>/",                            EvidenceDetailView.as_view(),            name="evidence-detail"),
    path("<uuid:pk>/review/",                     EvidenceReviewView.as_view(),            name="evidence-review"),
    path("<uuid:evidence_id>/custody/",           CustodyEventListCreateView.as_view(),   name="evidence-custody"),
    path("<uuid:evidence_id>/integrity/",         IntegrityRecordListCreateView.as_view(),name="evidence-integrity"),
]
