"""
tests/test_hindi_rerank_rule.py
────────────────────────────────
Queries that needed Hindi expansion are not re-ranked; English queries are.
The index and models are replaced by fakes, so nothing is loaded.

Run:
    pytest tests/test_hindi_rerank_rule.py -v
"""

import types

import pytest


@pytest.fixture
def fake_index(monkeypatch, settings, tmp_path):
    """Make search_persistent_index run against a one-passage fake index."""
    import ai.embeddings.indexer as indexer
    import ai.retrieval.bm25_index as bm25_mod
    import ai.retrieval.faiss_retriever as faiss_mod
    import apps.retrieval.services as services

    settings.FAISS_INDEX_PATH = str(tmp_path)
    passage = {"id": "w1_0", "section_id": 1, "text": "Section 303: Theft", "act_code": "BNS",
               "reference": "Section 303, BNS", "heading": "Theft", "result_type": "section",
               "verification_status": "EXTRACTED"}

    class Fake:
        is_ready = True
        passages = [passage]

        def query(self, q, top_k):
            return [(passage, 1.0)]

    monkeypatch.setattr(indexer, "index_exists", lambda path: True)
    monkeypatch.setattr(faiss_mod, "get_faiss_retriever", lambda: Fake())
    monkeypatch.setattr(bm25_mod.BM25Index, "load", staticmethod(lambda path: Fake()))

    calls = []
    monkeypatch.setattr(services, "_maybe_rerank",
                        lambda q, results, k: calls.append(q) or results)
    return services, calls


def test_english_query_is_reranked(fake_index):
    services, calls = fake_index
    services.search_persistent_index("punishment for theft", top_k=3)
    assert calls == ["punishment for theft"]


@pytest.mark.parametrize("query", ["chori ki saza", "चोरी की सज़ा"])
def test_hindi_query_is_not_reranked(fake_index, query):
    services, calls = fake_index
    results = services.search_persistent_index(query, top_k=3)
    assert calls == []
    assert results and results[0]["reference"] == "Section 303, BNS"


def test_rerank_false_skips_english_too(fake_index):
    services, calls = fake_index
    services.search_persistent_index("punishment for theft", top_k=3, rerank=False)
    assert calls == []
