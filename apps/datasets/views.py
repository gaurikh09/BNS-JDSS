"""datasets.views — read/write API for all annotation schema models."""

from rest_framework import generics, filters
from rest_framework.permissions import IsAuthenticated
from apps.accounts.permissions import CanReview

from .models import (
    ContradictionExample, EvidenceClaimRelationship,
    LegalNERAnnotation, RetrievalBenchmarkItem,
)
from .serializers import (
    ContradictionExampleSerializer,
    EvidenceClaimRelationshipSerializer,
    LegalNERAnnotationSerializer,
    RetrievalBenchmarkItemSerializer,
)


# ── LegalNER ──────────────────────────────────────────────────────────

class LegalNERListCreateView(generics.ListCreateAPIView):
    serializer_class   = LegalNERAnnotationSerializer
    permission_classes = [IsAuthenticated]
    filter_backends    = [filters.OrderingFilter]
    ordering_fields    = ["created_at", "label", "split", "reviewer_status"]
    ordering           = ["-created_at"]

    def get_queryset(self):
        qs = LegalNERAnnotation.objects.all()
        label = self.request.query_params.get("label")
        if label:
            qs = qs.filter(label=label.upper())
        split = self.request.query_params.get("split")
        if split:
            qs = qs.filter(split=split.upper())
        status = self.request.query_params.get("status")
        if status:
            qs = qs.filter(reviewer_status=status.upper())
        doc = self.request.query_params.get("document")
        if doc:
            qs = qs.filter(document_id=doc)
        return qs

    def perform_create(self, serializer):
        _stamp_review(self.request.user, serializer)


class LegalNERDetailView(generics.RetrieveUpdateDestroyAPIView):
    queryset          = LegalNERAnnotation.objects.all()
    serializer_class   = LegalNERAnnotationSerializer
    permission_classes = [IsAuthenticated]

    def perform_update(self, serializer):
        _stamp_review(self.request.user, serializer)

    def perform_destroy(self, instance):
        # Only a span a person added by hand may be deleted; a machine
        # suggestion is rejected instead, so the agreement count stays honest.
        from rest_framework.exceptions import PermissionDenied, ValidationError
        from apps.accounts.models import UserRole
        if getattr(self.request.user, "role", None) == UserRole.RESEARCH:
            raise PermissionDenied("Research accounts are read-only.")
        if instance.ai_suggested_label:
            raise ValidationError("Machine suggestions cannot be deleted; set reviewer_status to REJECTED.")
        instance.delete()


def _stamp_review(user, serializer):
    """Shared review rule for dataset labels: research accounts are read-only,
    and REVIEWED/REJECTED records who reviewed and when."""
    from django.utils import timezone
    from rest_framework.exceptions import PermissionDenied
    from apps.accounts.models import UserRole

    if getattr(user, "role", None) == UserRole.RESEARCH:
        raise PermissionDenied("Research accounts are read-only.")
    status = serializer.validated_data.get("reviewer_status")
    if status in ("REVIEWED", "REJECTED"):
        serializer.save(reviewed_by=user, reviewed_at=timezone.now())
    else:
        serializer.save()


class NERDocumentView(generics.GenericAPIView):
    """
    GET  /api/datasets/ner/document/<uuid>/
        The document text that annotation offsets refer to, its page
        boundaries, and its annotations.
    POST /api/datasets/ner/document/<uuid>/
        Run the legal NER tagger and save new spans as UNREVIEWED
        suggestions, then return the same payload plus counts.
    """
    permission_classes = [IsAuthenticated]

    def _document(self, request, doc_id):
        from django.shortcuts import get_object_or_404
        from rest_framework.exceptions import PermissionDenied
        from apps.cases.permissions import user_can_access_case
        from apps.documents.models import CaseDocument
        doc = get_object_or_404(CaseDocument.objects.select_related("case"), id=doc_id)
        if not user_can_access_case(request.user, doc.case):
            raise PermissionDenied("You do not have permission to access this case.")
        return doc

    def _payload(self, doc):
        from .services import document_text, ner_agreement
        text, spans = document_text(doc)
        anns = LegalNERAnnotation.objects.filter(document_id=doc.id).order_by("start_char")
        return {
            "document": {"id": str(doc.id), "title": doc.title,
                         "filename": doc.original_filename,
                         "document_type": doc.document_type,
                         "case": str(doc.case_id), "case_number": doc.case.case_number},
            "text": text,
            "pages": spans,
            "annotations": LegalNERAnnotationSerializer(anns, many=True).data,
            "agreement": ner_agreement(anns),
        }

    def get(self, request, doc_id):
        from rest_framework.response import Response
        return Response(self._payload(self._document(request, doc_id)))

    def post(self, request, doc_id):
        from rest_framework.exceptions import PermissionDenied
        from rest_framework.response import Response
        from apps.accounts.models import UserRole
        from .services import suggest_entities
        if getattr(request.user, "role", None) == UserRole.RESEARCH:
            raise PermissionDenied("Research accounts are read-only.")
        doc = self._document(request, doc_id)
        counts = suggest_entities(doc)
        return Response({**self._payload(doc), "suggestion_counts": counts})


# ── Evidence-Claim ─────────────────────────────────────────────────────

class EvidenceClaimListCreateView(generics.ListCreateAPIView):
    serializer_class   = EvidenceClaimRelationshipSerializer
    permission_classes = [IsAuthenticated]
    filter_backends    = [filters.OrderingFilter]
    ordering           = ["-created_at"]

    def get_queryset(self):
        qs = EvidenceClaimRelationship.objects.all()
        label = self.request.query_params.get("label")
        if label:
            qs = qs.filter(relationship_label=label.upper())
        case = self.request.query_params.get("case")
        if case:
            qs = qs.filter(case_id=case)
        split = self.request.query_params.get("split")
        if split:
            qs = qs.filter(split=split.upper())
        return qs


class EvidenceClaimDetailView(generics.RetrieveUpdateAPIView):
    queryset          = EvidenceClaimRelationship.objects.all()
    serializer_class   = EvidenceClaimRelationshipSerializer
    permission_classes = [IsAuthenticated]


# ── Contradiction ─────────────────────────────────────────────────────

class ContradictionListCreateView(generics.ListCreateAPIView):
    serializer_class   = ContradictionExampleSerializer
    permission_classes = [IsAuthenticated]
    filter_backends    = [filters.OrderingFilter]
    ordering           = ["-created_at"]

    def get_queryset(self):
        qs = ContradictionExample.objects.all()
        label = self.request.query_params.get("label")
        if label:
            qs = qs.filter(relationship_label=label.upper())
        split = self.request.query_params.get("split")
        if split:
            qs = qs.filter(split=split.upper())
        status = self.request.query_params.get("status")
        if status:
            qs = qs.filter(reviewer_status=status.upper())
        return qs


class ContradictionDetailView(generics.RetrieveUpdateAPIView):
    queryset          = ContradictionExample.objects.all()
    serializer_class   = ContradictionExampleSerializer
    permission_classes = [IsAuthenticated]

    def perform_update(self, serializer):
        _stamp_review(self.request.user, serializer)


# ── Retrieval Benchmark ───────────────────────────────────────────────

class RetrievalBenchmarkListCreateView(generics.ListCreateAPIView):
    serializer_class   = RetrievalBenchmarkItemSerializer
    permission_classes = [IsAuthenticated]
    filter_backends    = [filters.OrderingFilter]
    ordering           = ["query_id"]

    def get_queryset(self):
        qs = RetrievalBenchmarkItem.objects.all()
        qtype = self.request.query_params.get("type")
        if qtype:
            qs = qs.filter(query_type=qtype.upper())
        status = self.request.query_params.get("status")
        if status:
            qs = qs.filter(reviewer_status=status.upper())
        return qs


class RetrievalBenchmarkDetailView(generics.RetrieveUpdateAPIView):
    queryset          = RetrievalBenchmarkItem.objects.all()
    serializer_class   = RetrievalBenchmarkItemSerializer
    permission_classes = [IsAuthenticated]


# ── Dataset stats ──────────────────────────────────────────────────────

class DatasetStatsView(generics.GenericAPIView):
    """GET /api/datasets/stats/ — counts for all annotation types."""
    permission_classes = [IsAuthenticated]

    def get(self, request, *args, **kwargs):
        from rest_framework.response import Response
        return Response({
            "legal_ner": {
                "total": LegalNERAnnotation.objects.count(),
                "reviewed": LegalNERAnnotation.objects.filter(reviewer_status="REVIEWED").count(),
                "by_label": {
                    l[0]: LegalNERAnnotation.objects.filter(label=l[0]).count()
                    for l in LegalNERAnnotation.label.field.choices
                },
                "by_split": {
                    s[0]: LegalNERAnnotation.objects.filter(split=s[0]).count()
                    for s in LegalNERAnnotation.split.field.choices
                },
            },
            "evidence_claims": {
                "total": EvidenceClaimRelationship.objects.count(),
                "reviewed": EvidenceClaimRelationship.objects.filter(reviewer_status="REVIEWED").count(),
                "by_label": {
                    l[0]: EvidenceClaimRelationship.objects.filter(relationship_label=l[0]).count()
                    for l in EvidenceClaimRelationship.relationship_label.field.choices
                },
            },
            "contradictions": {
                "total": ContradictionExample.objects.count(),
                "reviewed": ContradictionExample.objects.filter(reviewer_status="REVIEWED").count(),
                "by_label": {
                    l[0]: ContradictionExample.objects.filter(relationship_label=l[0]).count()
                    for l in ContradictionExample.relationship_label.field.choices
                },
            },
            "retrieval_benchmark": {
                "total": RetrievalBenchmarkItem.objects.count(),
                "reviewed": RetrievalBenchmarkItem.objects.filter(reviewer_status="REVIEWED").count(),
                "by_type": {
                    t[0]: RetrievalBenchmarkItem.objects.filter(query_type=t[0]).count()
                    for t in RetrievalBenchmarkItem.query_type.field.choices
                },
            },
        })
