"""documents URL configuration."""

from django.urls import path

from .views import (
    CaseDocumentListView,
    DocumentDetailView,
    DocumentPageDetailView,
    DocumentPageListView,
    DocumentUploadView,
    PageCorrectionView,
    DocumentOCRView,
)

urlpatterns = [
    path("upload/", DocumentUploadView.as_view(), name="document-upload"),
    path("", CaseDocumentListView.as_view(), name="document-list"),
    path("<uuid:id>/", DocumentDetailView.as_view(), name="document-detail"),
    path("<uuid:doc_id>/pages/", DocumentPageListView.as_view(), name="document-pages"),
    path("<uuid:doc_id>/ocr/", DocumentOCRView.as_view(), name="document-ocr"),
    path(
        "<uuid:doc_id>/pages/<int:page_number>/",
        DocumentPageDetailView.as_view(),
        name="document-page-detail",
    ),
    path(
        "<uuid:doc_id>/pages/<int:page_number>/correct/",
        PageCorrectionView.as_view(),
        name="document-page-correct",
    ),
]
