"""
legal_sources.views
────────────────────
REST API for browsing the legal knowledge base and running
hybrid keyword + semantic searches.
"""

from rest_framework import generics, status
from rest_framework.permissions import IsAuthenticated, AllowAny
from rest_framework.response import Response
from rest_framework.views import APIView
from django_filters.rest_framework import DjangoFilterBackend
from rest_framework.filters import SearchFilter, OrderingFilter

from django.db.models import Q

from .models import Act, HindiStatus, Section, Judgment, VerificationStatus
from .serializers import (
    ActSerializer,
    JudgmentDetailSerializer,
    JudgmentListSerializer,
    LegalSearchResultSerializer,
    SectionDetailSerializer,
    SectionListSerializer,
)


class ActListView(generics.ListAPIView):
    """GET /api/legal-sources/acts/"""
    queryset = Act.objects.all()
    serializer_class = ActSerializer
    permission_classes = [IsAuthenticated]


class ActDetailView(generics.RetrieveAPIView):
    """GET /api/legal-sources/acts/{id}/"""
    queryset = Act.objects.all()
    serializer_class = ActSerializer
    permission_classes = [IsAuthenticated]


class SectionListView(generics.ListAPIView):
    """
    GET /api/legal-sources/sections/
    Supports ?act=BNS&search=theft&verification_status=HUMAN_REVIEWED
    """
    serializer_class = SectionListSerializer
    permission_classes = [IsAuthenticated]
    filter_backends = [SearchFilter, OrderingFilter]
    search_fields = ["section_number", "heading", "statutory_text", "punishment"]
    ordering_fields = ["act__code", "section_number"]
    ordering = ["act__code", "section_number"]

    def get_queryset(self):
        qs = Section.objects.select_related("act")
        act_code = self.request.query_params.get("act")
        vstatus  = self.request.query_params.get("verification_status")
        if act_code:
            qs = qs.filter(act__code=act_code.upper())
        if vstatus:
            qs = qs.filter(verification_status=vstatus.upper())
        term = self._devanagari_search()
        if term:
            # Devanagari search looks only at verified Hindi text; English
            # search behaviour (search_fields) is unchanged.
            qs = qs.filter(hindi_status=HindiStatus.VERIFIED).filter(
                Q(title_hi__icontains=term) | Q(text_hi__icontains=term))
        return qs

    def _devanagari_search(self) -> str:
        from ai.retrieval.query_expansion import has_devanagari
        term = (self.request.query_params.get("search") or "").strip()
        return term if term and has_devanagari(term) else ""

    def filter_queryset(self, queryset):
        if self._devanagari_search():
            return OrderingFilter().filter_queryset(self.request, queryset, self)
        return super().filter_queryset(queryset)


class SectionDetailView(generics.RetrieveAPIView):
    """GET /api/legal-sources/sections/{id}/"""
    queryset = Section.objects.select_related("act").prefetch_related("amendments")
    serializer_class = SectionDetailSerializer
    permission_classes = [IsAuthenticated]


class JudgmentListView(generics.ListAPIView):
    """GET /api/legal-sources/judgments/"""
    serializer_class = JudgmentListSerializer
    permission_classes = [IsAuthenticated]
    filter_backends = [SearchFilter, OrderingFilter]
    search_fields = ["case_title", "court", "citation", "relevant_passage"]
    ordering = ["-judgment_date"]

    def get_queryset(self):
        qs = Judgment.objects.all()
        vstatus = self.request.query_params.get("verification_status")
        if vstatus:
            qs = qs.filter(verification_status=vstatus.upper())
        return qs


class JudgmentDetailView(generics.RetrieveAPIView):
    """GET /api/legal-sources/judgments/{id}/"""
    queryset = Judgment.objects.prefetch_related("related_sections__act")
    serializer_class = JudgmentDetailSerializer
    permission_classes = [IsAuthenticated]


class LegalSearchView(APIView):
    """
    POST /api/legal-sources/search/
    Body: { "query": "theft punishment", "top_k": 10, "acts": ["BNS"] }

    Runs BM25 keyword search (always available) + FAISS vector search
    (when the index is built).  Returns merged, ranked results with
    source metadata so every result is traceable.

    Results include verification_status — callers must check this field
    before treating a result as an authoritative source.
    """
    permission_classes = [IsAuthenticated]

    def post(self, request):
        query = request.data.get("query", "").strip()
        top_k = min(int(request.data.get("top_k", 10)), 50)
        act_filter = request.data.get("acts", [])  # e.g. ["BNS", "BNSS"]

        if not query:
            return Response(
                {"error": "query is required."},
                status=status.HTTP_400_BAD_REQUEST,
            )

        if not Section.objects.exists():
            return Response({"results": [], "query": query, "total": 0})

        # Use the prebuilt on-disk index. The old path (run_hybrid_search)
        # re-encoded every section on each request, which takes minutes on a CPU.
        # The re-ranker is slow on a CPU, so it runs only when asked for.
        from apps.retrieval.services import search_persistent_index
        rerank = request.data.get("rerank", False) in (True, "true", "1", 1)
        results = search_persistent_index(
            query,
            act_codes=[a.upper() for a in act_filter] or None,
            top_k=top_k,
            rerank=None if rerank else False,
        )
        from apps.retrieval.services import attach_hindi
        results = attach_hindi(results)

        serializer = LegalSearchResultSerializer(results, many=True)
        return Response({
            "query": query,
            "total": len(results),
            "results": serializer.data,
        })


class LegalStatsView(APIView):
    """
    GET /api/legal-sources/stats/
    Returns counts of acts, sections by status, judgments.
    """
    permission_classes = [IsAuthenticated]

    def get(self, request):
        from django.db.models import Count

        section_stats = (
            Section.objects.values("act__code", "verification_status")
            .annotate(count=Count("id"))
            .order_by("act__code")
        )
        hindi_counts = {s.value: 0 for s in HindiStatus}
        for row in Section.objects.values("hindi_status").annotate(count=Count("id")).order_by():
            hindi_counts[row["hindi_status"]] = row["count"]

        return Response({
            "acts": Act.objects.count(),
            "sections": {
                "total": Section.objects.count(),
                "human_reviewed": Section.objects.filter(
                    verification_status=VerificationStatus.HUMAN_REVIEWED
                ).count(),
                "extracted": Section.objects.filter(
                    verification_status=VerificationStatus.EXTRACTED
                ).count(),
                "unverified": Section.objects.filter(
                    verification_status=VerificationStatus.UNVERIFIED
                ).count(),
                "indexed": Section.objects.filter(indexed=True).count(),
                "by_act": list(section_stats),
                "hindi": hindi_counts,
            },
            "judgments": {
                "total": Judgment.objects.count(),
                "indexed": Judgment.objects.filter(indexed=True).count(),
            },
        })
