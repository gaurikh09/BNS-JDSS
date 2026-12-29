"""
apps.retrieval.views
─────────────────────
Retrieval API endpoints.

POST /api/retrieval/search/
    Hybrid search (BM25 + FAISS) over the legal knowledge base.
    Accepts a query string and optional filters.
    Returns ranked results with full source metadata.

GET  /api/retrieval/status/
    Reports whether BM25 and FAISS indexes are built and ready.
"""

from rest_framework import status
from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response
from rest_framework.views import APIView

from apps.legal_sources.serializers import LegalSearchResultSerializer


class RetrievalSearchView(APIView):
    """
    POST /api/retrieval/search/

    Request body
    ------------
    {
        "query":     "theft punishment under BNS",   // required
        "top_k":     10,                              // optional, max 50
        "acts":      ["BNS", "BNSS"],                 // optional filter
        "use_cache": true                             // optional, default true
    }

    Response
    --------
    {
        "query":   "...",
        "total":   n,
        "mode":    "hybrid" | "bm25_only" | "vector_only",
        "results": [ { ...LegalSearchResult } ]
    }

    Notes
    -----
    - Every result carries verification_status — check before citing.
    - UNVERIFIED results are included but clearly labelled.
    - The `is_authoritative` field is True only for HUMAN_REVIEWED sections.
    """

    permission_classes = [IsAuthenticated]

    def post(self, request):
        query   = request.data.get("query", "").strip()
        top_k   = min(int(request.data.get("top_k", 10)), 50)
        acts    = request.data.get("acts", [])
        use_cache = request.data.get("use_cache", True)
        # Cross-encoder re-ranking is slow on CPU (about 12 s/query), so the
        # interactive search endpoint only uses it when the caller asks.
        rerank  = request.data.get("rerank", False) in (True, "true", "1", 1)

        if not query:
            return Response(
                {"error": "query is required."},
                status=status.HTTP_400_BAD_REQUEST,
            )

        from apps.retrieval.services import search_persistent_index
        from ai.embeddings.indexer import index_exists
        from django.conf import settings

        index_path = getattr(settings, "FAISS_INDEX_PATH", "")
        has_index  = bool(index_path) and index_exists(index_path)

        if has_index and use_cache:
            results = search_persistent_index(
                query, act_codes=acts or None, top_k=top_k,
                rerank=None if rerank else False,
            )
            mode = "hybrid+rerank" if (rerank and any("rerank_score" in r for r in results)) else "hybrid"
        else:
            # Fall back to in-memory retrieval over the full DB
            from apps.legal_sources.models import Section
            from apps.retrieval.services import run_hybrid_search
            qs = Section.objects.select_related("act")
            if acts:
                qs = qs.filter(act__code__in=[a.upper() for a in acts])
            results = run_hybrid_search(query, list(qs), top_k=top_k)
            mode = "in_memory"

        serializer = LegalSearchResultSerializer(results, many=True)
        return Response({
            "query":   query,
            "total":   len(results),
            "mode":    mode,
            "results": serializer.data,
        })


class RetrievalStatusView(APIView):
    """
    GET /api/retrieval/status/
    Reports index build state and section counts.
    """

    permission_classes = [IsAuthenticated]

    def get(self, request):
        from django.conf import settings
        from ai.embeddings.indexer import index_exists
        from ai.retrieval.bm25_index import BM25_INDEX_FILE
        from pathlib import Path
        from apps.legal_sources.models import Section

        index_path = getattr(settings, "FAISS_INDEX_PATH", "")
        faiss_ready = bool(index_path) and index_exists(index_path)
        bm25_ready  = bool(index_path) and (
            Path(index_path) / BM25_INDEX_FILE
        ).exists()

        total      = Section.objects.count()
        indexed    = Section.objects.filter(indexed=True).count()

        try:
            from ai.embeddings.encoder import get_encoder
            enc = get_encoder()
            embedding_model = enc.__class__.__name__
        except Exception:
            embedding_model = "unknown"

        return Response({
            "faiss_index_ready": faiss_ready,
            "bm25_index_ready":  bm25_ready,
            "index_path":        index_path or "(not configured)",
            "embedding_model":   embedding_model,
            "sections": {
                "total":   total,
                "indexed": indexed,
            },
            "instructions": (
                "Run 'python manage.py build_legal_index' to build the index. "
                "Install faiss-cpu for vector search."
            ),
        })
