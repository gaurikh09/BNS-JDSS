"""
evidence.views
───────────────
Evidence register CRUD, chain-of-custody events, and integrity records.
"""

from django.shortcuts import get_object_or_404
from django.utils import timezone
from rest_framework import generics, status
from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response
from rest_framework.views import APIView

from apps.accounts.permissions import CanReview, CanUploadDocuments
from apps.cases.models import Case

from .models import (
    ChainOfCustodyEvent, EvidenceIntegrityRecord, EvidenceItem,
    ReviewStatus,
)
from .serializers import (
    ChainOfCustodyEventSerializer,
    EvidenceIntegrityRecordSerializer,
    EvidenceItemCreateSerializer,
    EvidenceItemDetailSerializer,
    EvidenceItemListSerializer,
)


# ── Evidence Items ─────────────────────────────────────────────────────

class EvidenceListCreateView(generics.ListCreateAPIView):
    """
    GET  /api/evidence/?case=<uuid>   — list evidence for a case
    POST /api/evidence/               — register a new evidence item
    """
    permission_classes = [IsAuthenticated]

    def get_serializer_class(self):
        if self.request.method == "POST":
            return EvidenceItemCreateSerializer
        return EvidenceItemListSerializer

    def get_queryset(self):
        case_id = self.request.query_params.get("case")
        qs = EvidenceItem.objects.select_related("case", "registered_by")
        if case_id:
            qs = qs.filter(case_id=case_id)
        else:
            qs = qs.filter(case__created_by=self.request.user)
        # Optional filters
        category = self.request.query_params.get("category")
        if category:
            qs = qs.filter(category=category.upper())
        party = self.request.query_params.get("party")
        if party:
            qs = qs.filter(party_relying=party.upper())
        return qs

    def create(self, request, *args, **kwargs):
        serializer = self.get_serializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        item = serializer.save(registered_by=request.user)
        detail = EvidenceItemDetailSerializer(item, context={"request": request})
        return Response(detail.data, status=status.HTTP_201_CREATED)


class EvidenceDetailView(generics.RetrieveUpdateAPIView):
    """
    GET   /api/evidence/<uuid>/
    PATCH /api/evidence/<uuid>/
    """
    permission_classes = [IsAuthenticated]

    def get_serializer_class(self):
        if self.request.method in ("PUT", "PATCH"):
            return EvidenceItemCreateSerializer
        return EvidenceItemDetailSerializer

    def get_queryset(self):
        return EvidenceItem.objects.select_related("case", "registered_by", "reviewed_by") \
            .prefetch_related("custody_events", "integrity_records")


# ── Chain of Custody ───────────────────────────────────────────────────

class CustodyEventListCreateView(generics.ListCreateAPIView):
    """
    GET  /api/evidence/<evidence_id>/custody/
    POST /api/evidence/<evidence_id>/custody/
    """
    serializer_class   = ChainOfCustodyEventSerializer
    permission_classes = [IsAuthenticated]

    def _get_evidence(self):
        return get_object_or_404(EvidenceItem, id=self.kwargs["evidence_id"])

    def get_queryset(self):
        return ChainOfCustodyEvent.objects.filter(
            evidence=self._get_evidence()
        ).order_by("event_date")

    def perform_create(self, serializer):
        serializer.save(
            evidence=self._get_evidence(),
            recorded_by=self.request.user,
        )


# ── Integrity Records ─────────────────────────────────────────────────

class IntegrityRecordListCreateView(generics.ListCreateAPIView):
    """
    GET  /api/evidence/<evidence_id>/integrity/
    POST /api/evidence/<evidence_id>/integrity/
    """
    serializer_class   = EvidenceIntegrityRecordSerializer
    permission_classes = [IsAuthenticated]

    def _get_evidence(self):
        return get_object_or_404(EvidenceItem, id=self.kwargs["evidence_id"])

    def get_queryset(self):
        return EvidenceIntegrityRecord.objects.filter(
            evidence=self._get_evidence()
        ).order_by("-recorded_at")

    def create(self, request, *args, **kwargs):
        evidence = self._get_evidence()
        data     = request.data.copy()
        rec = EvidenceIntegrityRecord.objects.create(
            evidence          = evidence,
            hash_algorithm    = data.get("hash_algorithm", "SHA256"),
            hash_value        = data.get("hash_value", ""),
            file_size_bytes   = data.get("file_size_bytes", 0),
            original_filename = data.get("original_filename", ""),
            notes             = data.get("notes", ""),
            recorded_by       = request.user,
        )
        return Response(
            EvidenceIntegrityRecordSerializer(rec).data,
            status=status.HTTP_201_CREATED,
        )


# ── Reviewer actions ───────────────────────────────────────────────────

class EvidenceReviewView(APIView):
    """
    POST /api/evidence/<uuid>/review/
    Reviewer marks evidence as reviewed / flagged and adds notes.
    Requires CanReview permission.
    """
    permission_classes = [IsAuthenticated, CanReview]

    def post(self, request, pk):
        item         = get_object_or_404(EvidenceItem, id=pk)
        new_status   = request.data.get("review_status", ReviewStatus.REVIEWED)
        notes        = request.data.get("notes", "")

        if new_status not in [s[0] for s in ReviewStatus.choices]:
            return Response(
                {"error": f"Invalid review_status. Choices: {[s[0] for s in ReviewStatus.choices]}"},
                status=status.HTTP_400_BAD_REQUEST,
            )

        item.review_status  = new_status
        item.reviewer_notes = notes
        item.reviewed_by    = request.user
        item.reviewed_at    = timezone.now()
        item.save(update_fields=["review_status", "reviewer_notes", "reviewed_by", "reviewed_at"])

        return Response(EvidenceItemDetailSerializer(item).data)
