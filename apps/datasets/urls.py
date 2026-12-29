"""datasets URL configuration."""

from django.urls import path
from .views import (
    ContradictionDetailView,
    ContradictionListCreateView,
    DatasetStatsView,
    EvidenceClaimDetailView,
    EvidenceClaimListCreateView,
    LegalNERDetailView,
    LegalNERListCreateView,
    NERDocumentView,
    RetrievalBenchmarkDetailView,
    RetrievalBenchmarkListCreateView,
)

urlpatterns = [
    path("ner/",                    LegalNERListCreateView.as_view(),       name="dataset-ner-list"),
    path("ner/<uuid:pk>/",          LegalNERDetailView.as_view(),           name="dataset-ner-detail"),
    path("ner/document/<uuid:doc_id>/", NERDocumentView.as_view(),          name="dataset-ner-document"),
    path("evidence-claims/",        EvidenceClaimListCreateView.as_view(),  name="dataset-evclaim-list"),
    path("evidence-claims/<uuid:pk>/", EvidenceClaimDetailView.as_view(),   name="dataset-evclaim-detail"),
    path("contradictions/",         ContradictionListCreateView.as_view(),  name="dataset-contradiction-list"),
    path("contradictions/<uuid:pk>/", ContradictionDetailView.as_view(),    name="dataset-contradiction-detail"),
    path("retrieval-benchmark/",    RetrievalBenchmarkListCreateView.as_view(), name="dataset-retrieval-list"),
    path("retrieval-benchmark/<uuid:pk>/", RetrievalBenchmarkDetailView.as_view(), name="dataset-retrieval-detail"),
    path("stats/",                   DatasetStatsView.as_view(),             name="dataset-stats"),
]
