"""
tests/test_retrieval.py
────────────────────────
Unit tests for the BM25 index, hybrid retriever, and retrieval service.
These tests have no external model dependency — MockEncoder is always used.

Run:
    pytest tests/test_retrieval.py -v
"""

import os
import sys
from pathlib import Path

import pytest

PROJECT_ROOT = Path(__file__).parent.parent
sys.path.insert(0, str(PROJECT_ROOT))
os.environ.setdefault("DJANGO_SETTINGS_MODULE", "config.settings.test")


# ── BM25 unit tests ───────────────────────────────────────────────────

class TestBM25Index:
    """Pure Python — no Django DB needed."""

    def _make_passages(self):
        return [
            {"id": 1, "text": "Whoever commits theft movable property dishonestly shall be punished.",
             "act_code": "BNS", "reference": "BNS s.303", "heading": "Theft",
             "source_url": "", "verification_status": "EXTRACTED"},
            {"id": 2, "text": "Whoever voluntarily causes grievous hurt shall be punished with imprisonment.",
             "act_code": "BNS", "reference": "BNS s.115", "heading": "Grievous Hurt",
             "source_url": "", "verification_status": "EXTRACTED"},
            {"id": 3, "text": "Culpable homicide is murder if act done with intention of causing death.",
             "act_code": "BNS", "reference": "BNS s.100", "heading": "Murder",
             "source_url": "", "verification_status": "EXTRACTED"},
            {"id": 4, "text": "No confession made to a police officer shall be proved.",
             "act_code": "BSA", "reference": "BSA s.26", "heading": "Confession",
             "source_url": "", "verification_status": "EXTRACTED"},
        ]

    def test_build_and_query(self):
        from ai.retrieval.bm25_index import BM25Index
        idx = BM25Index()
        idx.build(self._make_passages())
        assert idx.is_ready
        assert len(idx) == 4

    def test_query_returns_relevant_result(self):
        from ai.retrieval.bm25_index import BM25Index
        idx = BM25Index()
        idx.build(self._make_passages())
        results = idx.query("theft movable property", top_k=2)
        assert len(results) > 0
        top_passage, top_score = results[0]
        assert top_passage["id"] == 1, (
            f"Expected passage 1 (Theft) at top, got id={top_passage['id']}"
        )

    def test_scores_normalised_to_01(self):
        from ai.retrieval.bm25_index import BM25Index
        idx = BM25Index()
        idx.build(self._make_passages())
        results = idx.query("murder death homicide", top_k=4)
        for _, score in results:
            assert 0.0 <= score <= 1.0, f"Score out of range: {score}"

    def test_scores_sorted_descending(self):
        from ai.retrieval.bm25_index import BM25Index
        idx = BM25Index()
        idx.build(self._make_passages())
        results = idx.query("punishment imprisonment", top_k=4)
        scores = [s for _, s in results]
        assert scores == sorted(scores, reverse=True)

    def test_empty_query_returns_empty(self):
        from ai.retrieval.bm25_index import BM25Index
        idx = BM25Index()
        idx.build(self._make_passages())
        assert idx.query("", top_k=5) == []

    def test_unbuilt_index_returns_empty(self):
        from ai.retrieval.bm25_index import BM25Index
        idx = BM25Index()
        assert idx.query("theft", top_k=5) == []

    def test_top_k_respected(self):
        from ai.retrieval.bm25_index import BM25Index
        idx = BM25Index()
        idx.build(self._make_passages())
        results = idx.query("shall be punished", top_k=2)
        assert len(results) <= 2

    def test_save_and_load(self, tmp_path):
        from ai.retrieval.bm25_index import BM25Index
        idx = BM25Index()
        idx.build(self._make_passages())
        assert idx.save(str(tmp_path))

        loaded = BM25Index.load(str(tmp_path))
        assert loaded is not None
        assert loaded.is_ready
        assert len(loaded) == 4

        results = loaded.query("theft", top_k=2)
        assert len(results) > 0

    def test_tokeniser_handles_unicode(self):
        from ai.retrieval.bm25_index import _tokenise
        tokens = _tokenise("भारतीय दण्ड संहिता theft IPC")
        # Should not crash; legal terms preserved
        assert "theft" in tokens
        assert "ipc" in tokens

    def test_singleton_cache_reset(self):
        from ai.retrieval.bm25_index import get_bm25_index, reset_bm25_cache
        reset_bm25_cache()
        idx = get_bm25_index()
        assert idx is not None
        reset_bm25_cache()


# ── MockEncoder unit tests ────────────────────────────────────────────

class TestMockEncoder:
    def test_encode_returns_correct_shape(self):
        from ai.embeddings.encoder import MockEncoder
        enc = MockEncoder(dim=64)
        vecs = enc.encode(["text one", "text two", "text three"])
        assert vecs.shape == (3, 64)

    def test_encode_normalised(self):
        import numpy as np
        from ai.embeddings.encoder import MockEncoder
        enc = MockEncoder(dim=128)
        vecs = enc.encode(["some legal text"])
        norm = float(np.linalg.norm(vecs[0]))
        assert abs(norm - 1.0) < 1e-5, f"Vector not normalised: norm={norm}"

    def test_deterministic(self):
        import numpy as np
        from ai.embeddings.encoder import MockEncoder
        enc = MockEncoder(dim=128)
        v1 = enc.encode(["same text"])
        v2 = enc.encode(["same text"])
        assert np.allclose(v1, v2)

    def test_different_texts_differ(self):
        import numpy as np
        from ai.embeddings.encoder import MockEncoder
        enc = MockEncoder(dim=128)
        v1 = enc.encode(["theft under BNS"])
        v2 = enc.encode(["murder under BNS"])
        assert not np.allclose(v1, v2)

    def test_dimension_property(self):
        from ai.embeddings.encoder import MockEncoder
        enc = MockEncoder(dim=256)
        assert enc.dimension == 256


# ── Hybrid retriever unit tests ───────────────────────────────────────

class TestHybridRetriever:
    def _passages(self):
        return [
            {"id": 1, "text": "Theft is taking movable property dishonestly without consent.",
             "act_code": "BNS", "reference": "Section 303, BNS, 2023",
             "heading": "Theft", "source_url": "https://example.com",
             "verification_status": "EXTRACTED"},
            {"id": 2, "text": "Grievous hurt includes fracture dislocation of bone or tooth.",
             "act_code": "BNS", "reference": "Section 116, BNS, 2023",
             "heading": "Grievous Hurt", "source_url": "https://example.com",
             "verification_status": "EXTRACTED"},
            {"id": 3, "text": "Murder culpable homicide intention to cause death.",
             "act_code": "BNS", "reference": "Section 100, BNS, 2023",
             "heading": "Murder", "source_url": "https://example.com",
             "verification_status": "HUMAN_REVIEWED"},
            {"id": 4, "text": "Confession to police officer not to be proved as evidence.",
             "act_code": "BSA", "reference": "Section 26, BSA, 2023",
             "heading": "Confession", "source_url": "https://example.com",
             "verification_status": "EXTRACTED"},
            {"id": 5, "text": "Bail may be granted for bailable offences by police officer.",
             "act_code": "BNSS", "reference": "Section 478, BNSS, 2023",
             "heading": "Bail", "source_url": "https://example.com",
             "verification_status": "EXTRACTED"},
        ]

    def test_retrieve_returns_list(self):
        from ai.retrieval.hybrid_retriever import retrieve
        results = retrieve("theft", self._passages(), top_k=5)
        assert isinstance(results, list)
        assert len(results) > 0

    def test_result_has_required_fields(self):
        from ai.retrieval.hybrid_retriever import retrieve
        results = retrieve("theft movable property", self._passages(), top_k=3)
        required = {
            "result_type", "object_id", "act_code", "reference",
            "heading", "snippet", "source_url", "verification_status",
            "is_authoritative", "combined_score",
        }
        for r in results:
            missing = required - set(r.keys())
            assert not missing, f"Missing fields: {missing}"

    def test_theft_query_returns_section_303(self):
        from ai.retrieval.hybrid_retriever import retrieve
        results = retrieve("theft movable property dishonestly", self._passages(), top_k=5)
        references = [r["reference"] for r in results]
        assert any("303" in ref for ref in references), (
            f"BNS s.303 not in top results: {references}"
        )

    def test_combined_score_sorted_descending(self):
        from ai.retrieval.hybrid_retriever import retrieve
        results = retrieve("punishment imprisonment", self._passages(), top_k=5)
        scores = [r["combined_score"] for r in results]
        assert scores == sorted(scores, reverse=True)

    def test_human_reviewed_is_authoritative(self):
        from ai.retrieval.hybrid_retriever import retrieve
        results = retrieve("murder death homicide", self._passages(), top_k=5)
        for r in results:
            if r["verification_status"] == "HUMAN_REVIEWED":
                assert r["is_authoritative"] is True
            else:
                assert r["is_authoritative"] is False

    def test_top_k_limit_enforced(self):
        from ai.retrieval.hybrid_retriever import retrieve
        results = retrieve("punishment", self._passages(), top_k=2)
        assert len(results) <= 2

    def test_empty_passages_returns_empty(self):
        from ai.retrieval.hybrid_retriever import retrieve
        assert retrieve("theft", [], top_k=5) == []

    def test_snippet_length(self):
        from ai.retrieval.hybrid_retriever import retrieve, SNIPPET_LEN
        results = retrieve("theft", self._passages(), top_k=5)
        for r in results:
            # snippet must not exceed SNIPPET_LEN + "…" character
            assert len(r["snippet"]) <= SNIPPET_LEN + 1


# ── Retrieval API tests ───────────────────────────────────────────────

@pytest.mark.django_db
class TestRetrievalAPI:
    @pytest.fixture
    def sections_in_db(self, db):
        from apps.legal_sources.models import Act, Section
        act = Act.objects.create(code="BNS", full_name="Bharatiya Nyaya Sanhita", year=2023)
        Section.objects.create(
            act=act, section_number="303", heading="Theft",
            statutory_text="Whoever intending to take dishonestly movable property commits theft.",
            punishment="Rigorous imprisonment 1-3 years and fine.",
            bailable=False, cognizable=True,
        )
        Section.objects.create(
            act=act, section_number="115", heading="Voluntarily causing grievous hurt",
            statutory_text="Whoever voluntarily causes grievous hurt shall be punished.",
            punishment="Imprisonment up to 7 years and fine.",
            bailable=False, cognizable=True,
        )

    def test_search_endpoint_requires_auth(self, anon_client):
        response = anon_client.post("/api/retrieval/search/", {"query": "theft"}, format="json")
        assert response.status_code == status.HTTP_401_UNAUTHORIZED

    def test_search_requires_query(self, prosecution_client, sections_in_db):
        response = prosecution_client.post("/api/retrieval/search/", {}, format="json")
        assert response.status_code == status.HTTP_400_BAD_REQUEST

    def test_search_returns_results(self, prosecution_client, sections_in_db):
        response = prosecution_client.post(
            "/api/retrieval/search/",
            {"query": "theft movable property", "top_k": 5},
            format="json",
        )
        assert response.status_code == status.HTTP_200_OK
        data = response.json()
        assert "results" in data
        assert "query" in data
        assert "total" in data
        assert data["total"] > 0

    def test_status_endpoint(self, prosecution_client, sections_in_db):
        response = prosecution_client.get("/api/retrieval/status/")
        assert response.status_code == status.HTTP_200_OK
        data = response.json()
        assert "faiss_index_ready" in data
        assert "bm25_index_ready"  in data
        assert "sections" in data
        assert data["sections"]["total"] >= 2

    def test_management_command_dry_run(self, sections_in_db):
        """build_legal_index --dry-run should not write any files."""
        import tempfile, os
        from django.core.management import call_command
        from io import StringIO
        out = StringIO()
        call_command("build_legal_index", "--dry-run", stdout=out)
        output = out.getvalue()
        assert "DRY-RUN" in output or "Would index" in output


import pytest
from rest_framework import status
