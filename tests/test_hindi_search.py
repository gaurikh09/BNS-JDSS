"""Hindi index build and Devanagari search (MockEncoder, temp index dirs)."""
import pytest

from apps.legal_sources.models import Act, HindiStatus, Section


def _reset():
    from ai.retrieval.bm25_index import reset_bm25_cache
    from ai.retrieval.faiss_retriever import reset_faiss_cache
    from ai.retrieval.hindi_index import reset_hindi_cache
    reset_bm25_cache(); reset_faiss_cache(); reset_hindi_cache()


@pytest.fixture
def corpus(db, settings, tmp_path):
    settings.FAISS_INDEX_PATH = str(tmp_path / "en")
    settings.HINDI_INDEX_PATH = str(tmp_path / "hi")
    a = Act.objects.create(code="BNS", full_name="Bharatiya Nyaya Sanhita, 2023", year=2023)
    rows = [
        ("103", "Punishment for murder", "Whoever commits murder shall be punished with death.",
         "हत्या के लिए दंड", "103. (1) जो कोई हत्या करेगा, वह मृत्यु से दंडित किया जाएगा ।", "verified"),
        ("303", "Theft", "Whoever intending to take dishonestly any movable property commits theft.",
         "चोरी", "303. जो कोई किसी जंगम संपत्ति को बेईमानी से लेने का आशय रखते हुए चोरी करता है ।", "verified"),
        ("318", "Cheating", "Whoever, by deceiving any person, fraudulently induces the person so deceived.",
         "छल", "318. जो कोई किसी व्यक्ति से प्रवंचना कर कपटपूर्वक उत्प्रेरित करता है ।", "verified"),
        ("64", "Punishment for rape", "Whoever commits rape shall be punished with imprisonment.",
         "", "", "needs_review"),
    ]
    out = {}
    for num, head, text, t_hi, x_hi, st in rows:
        out[num] = Section.objects.create(act=a, section_number=num, heading=head, statutory_text=text,
                                          title_hi=t_hi, text_hi=x_hi, hindi_status=st,
                                          hindi_source="bns_hi.pdf p.1-1")
    # a needs_review row that still has stray text must not be indexed
    Section.objects.filter(pk=out["64"].pk).update(text_hi="64. बलात्कार का पाठ जो अविश्वसनीय है ।")
    from apps.retrieval.services import build_hindi_index, build_persistent_index
    _reset()
    assert build_persistent_index(force=True)["success"]
    res = build_hindi_index(force=True)
    assert res["success"] and res["section_count"] == 3
    _reset()
    yield out
    _reset()


def test_hindi_index_only_verified(corpus):
    from ai.retrieval.hindi_index import get_hindi_index
    idx = get_hindi_index()
    ids = {p["section_id"] for p in idx.passages}
    assert ids == {corpus["103"].id, corpus["303"].id, corpus["318"].id}
    assert all(p["id"].startswith("hw") and p["lang"] == "hi" for p in idx.passages)
    assert all(p["text"].startswith("धारा ") for p in idx.passages)


def test_build_hindi_index_does_not_touch_indexed_flag(corpus):
    Section.objects.update(indexed=False)
    from apps.retrieval.services import build_hindi_index
    build_hindi_index(force=True)
    assert not Section.objects.filter(indexed=True).exists()


def test_devanagari_query_finds_hindi_section(corpus, monkeypatch):
    from ai.retrieval import hybrid_retriever as hr
    from apps.retrieval.services import search_persistent_index
    # MockEncoder vectors are random, so rank on BM25 alone here
    monkeypatch.setattr(hr, "BM25_WEIGHT", 1.0)
    monkeypatch.setattr(hr, "VECTOR_WEIGHT", 0.0)
    results = search_persistent_index("जंगम संपत्ति बेईमानी", top_k=3, rerank=False)
    assert results[0]["object_id"] == corpus["303"].id
    assert "जंगम" in results[0]["matched_text"]


def test_hindi_dense_scores_jointly_normalised(corpus):
    from ai.retrieval.faiss_retriever import get_faiss_retriever
    from ai.retrieval.bm25_index import BM25Index
    from ai.retrieval.hindi_index import get_hindi_index
    from apps.retrieval.services import _score_maps_with_hindi
    from django.conf import settings
    bm, vec = _score_maps_with_hindi("हत्या", get_faiss_retriever(), BM25Index.load(settings.FAISS_INDEX_PATH),
                                     get_hindi_index())
    assert max(vec.values()) == pytest.approx(1.0)
    assert sum(1 for v in vec.values() if v == pytest.approx(1.0)) == 1   # one best over both indexes
    assert max(bm.values()) == pytest.approx(1.0)


def test_english_query_never_loads_hindi_index(corpus, monkeypatch):
    import ai.retrieval.hindi_index as hidx
    from apps.retrieval.services import search_persistent_index

    def boom():
        raise AssertionError("Hindi index loaded for an English query")
    monkeypatch.setattr(hidx, "get_hindi_index", boom)
    assert search_persistent_index("punishment for theft", top_k=3, rerank=False)
    assert search_persistent_index("chori ki saza", top_k=3, rerank=False) is not None


def test_missing_hindi_index_keeps_existing_behaviour(corpus, settings, tmp_path):
    from apps.retrieval.services import search_persistent_index
    with_hi = search_persistent_index("हत्या", top_k=3, rerank=False)
    settings.HINDI_INDEX_PATH = str(tmp_path / "absent")
    _reset()
    without = search_persistent_index("हत्या", top_k=3, rerank=False)
    assert isinstance(without, list)
    assert all(not str(r.get("matched_text", "")).startswith("धारा") for r in without)
    assert with_hi


def test_kill_switch(corpus, settings, monkeypatch):
    import ai.retrieval.hindi_index as hidx
    from apps.retrieval.services import search_persistent_index
    settings.HINDI_RETRIEVAL_ENABLED = False
    monkeypatch.setattr(hidx, "get_hindi_index", lambda: (_ for _ in ()).throw(AssertionError("called")))
    search_persistent_index("हत्या", top_k=3, rerank=False)
