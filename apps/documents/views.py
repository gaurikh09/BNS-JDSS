"""
documents.views
────────────────
Document upload, listing, page retrieval, and extraction correction endpoints.
"""

from django.shortcuts import get_object_or_404
from rest_framework import generics, status
from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response
from rest_framework.views import APIView

from apps.accounts.permissions import CanReview, CanUploadDocuments
from apps.cases.models import Case
from apps.cases.permissions import accessible_cases_filter, user_can_access_case
from rest_framework.exceptions import PermissionDenied

from .models import CaseDocument, DocumentPage
from .serializers import (
    CaseDocumentDetailSerializer,
    CaseDocumentListSerializer,
    DocumentPageSerializer,
    DocumentUploadSerializer,
    ExtractionCorrectionSerializer,
)
from .services import apply_correction, compute_sha256, detect_mime_type, extract_and_save


class DocumentUploadView(APIView):
    """
    POST /api/documents/upload/
    Upload a document, compute its hash, run extraction, return result.
    Requires: CanUploadDocuments permission.
    """

    permission_classes = [IsAuthenticated, CanUploadDocuments]

    def post(self, request):
        serializer = DocumentUploadSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)

        uploaded_file = request.FILES["file"]
        # No case-ownership check here: defence counsel file into a case the
        # prosecution registered, and filing makes them a participant.

        # Compute hash and mime before saving
        sha256 = compute_sha256(uploaded_file)
        mime = detect_mime_type(uploaded_file, uploaded_file.name)

        # Create the document record (file is saved to disk here)
        document = serializer.save(
            uploader=request.user,
            original_filename=uploaded_file.name,
            sha256_hash=sha256,
            file_size_bytes=uploaded_file.size,
            mime_type=mime,
        )

        # Run extraction synchronously (Phase 1; Celery task in later phases)
        document = extract_and_save(document)

        response_serializer = CaseDocumentDetailSerializer(
            document, context={"request": request}
        )
        return Response(response_serializer.data, status=status.HTTP_201_CREATED)


class CaseDocumentListView(generics.ListAPIView):
    """
    GET /api/documents/?case=<uuid>
    List all documents for a case.
    """

    serializer_class = CaseDocumentListSerializer
    permission_classes = [IsAuthenticated]

    def get_queryset(self):
        qs = CaseDocument.objects.filter(accessible_cases_filter(self.request.user))
        case_id = self.request.query_params.get("case")
        if case_id:
            return qs.filter(case_id=case_id)
        return qs


class DocumentDetailView(generics.RetrieveAPIView):
    """
    GET /api/documents/<id>/
    Full document detail including all pages.
    """

    serializer_class = CaseDocumentDetailSerializer
    permission_classes = [IsAuthenticated]
    lookup_field = "id"

    def get_queryset(self):
        return CaseDocument.objects.filter(accessible_cases_filter(self.request.user))


class DocumentPageListView(generics.ListAPIView):
    """
    GET /api/documents/<doc_id>/pages/
    Return all extracted pages for a document.
    """

    serializer_class = DocumentPageSerializer
    permission_classes = [IsAuthenticated]

    def get_queryset(self):
        doc = get_object_or_404(_visible_docs(self.request.user), id=self.kwargs["doc_id"])
        return DocumentPage.objects.filter(document=doc).order_by("page_number")


class DocumentPageDetailView(generics.RetrieveAPIView):
    """
    GET /api/documents/<doc_id>/pages/<page_number>/
    Single extracted page.
    """

    serializer_class = DocumentPageSerializer
    permission_classes = [IsAuthenticated]

    def get_object(self):
        doc = get_object_or_404(_visible_docs(self.request.user), id=self.kwargs["doc_id"])
        return get_object_or_404(
            DocumentPage, document=doc, page_number=self.kwargs["page_number"]
        )


class PageCorrectionView(APIView):
    """
    POST /api/documents/<doc_id>/pages/<page_number>/correct/
    Reviewer submits a corrected text for a page.
    Requires: CanReview permission.
    """

    permission_classes = [IsAuthenticated, CanReview]

    def post(self, request, doc_id, page_number):
        doc = get_object_or_404(_visible_docs(request.user), id=doc_id)
        page = get_object_or_404(DocumentPage, document=doc, page_number=page_number)

        corrected_text = request.data.get("corrected_text", "").strip()
        reason = request.data.get("reason", "")

        if not corrected_text:
            return Response(
                {"error": "corrected_text is required."},
                status=status.HTTP_400_BAD_REQUEST,
            )

        page = apply_correction(page, corrected_text, reason, request.user)

        # Return the latest correction record
        correction = page.corrections.first()
        serializer = ExtractionCorrectionSerializer(correction)
        return Response(serializer.data, status=status.HTTP_200_OK)


def _visible_docs(user):
    return CaseDocument.objects.filter(accessible_cases_filter(user))


class DocumentOCRView(APIView):
    """
    POST /api/documents/<doc_id>/ocr/
    Re-extract a PDF with OCR (EasyOCR). Meant for documents whose status is
    NEEDS_OCR; works without USE_OCR=True because a person asked for it.
    Existing pages are replaced; corrections stay in ExtractionCorrection.
    """
    permission_classes = [IsAuthenticated, CanUploadDocuments]

    def post(self, request, doc_id):
        doc = get_object_or_404(_visible_docs(request.user), id=doc_id)
        if not (doc.mime_type == "application/pdf" or doc.original_filename.lower().endswith(".pdf")):
            return Response({"error": "OCR is only available for PDF files."},
                            status=status.HTTP_400_BAD_REQUEST)
        from ai.extraction.ocr_adapter import _is_available, tesseract_hindi_available
        if not (_is_available() or tesseract_hindi_available()):
            return Response({"error": "No OCR engine is installed on the server (EasyOCR or Tesseract with Hindi data)."},
                            status=status.HTTP_503_SERVICE_UNAVAILABLE)
        doc = extract_and_save(doc, force_ocr=True)
        return Response(CaseDocumentDetailSerializer(doc, context={"request": request}).data)
