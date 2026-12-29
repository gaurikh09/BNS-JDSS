"""
apps.retrieval.services
────────────────────────
Service layer between Django views / management commands and the
ai.retrieval layer.

Views call these functions. They never import ai/ internals directly.

Public API
----------
run_hybrid_search(query, sections, top_k) → list[dict]
    Run in-memory BM25 + FAISS hybrid search over the provided sections.
    Used by the per-request LegalSearchView (no persistent index needed).

build_persistent_index(act_codes, force) → dict
    Build and save BM25 + FAISS indexes to disk.
    Used by the build_legal_index management command.

search_persistent_index(query, act_codes, top_k) → list[dict]
    Query the on-disk FAISS index + BM25 index.
    Falls back to in-memory BM25-only if the index is missing.
"""

import logging
from typing import Dict, List, Optional

logger = logging.getLogger(__name__)


# ── In-memory hybrid search (per request) ────────────────────────────

def run_hybrid_search(
    query: str,
    sections,           # Django queryset or list of Section instances
    top_k: int = 10,
) -> List[Dict]:
    """
    Build a transient in-memory BM25 + FAISS index over the supplied
    sections and return ranked results.

    This is suitable for the per-request search endpoint where
    the corpus may be filtered by act or other criteria and a persistent
    index would be stale.  For large corpora (thousands of sections) the
    build_persistent_index / search_persistent_index path is faster.
    """
    from ai.retrieval.hybrid_retriever import retrieve, _sections_to_passages

    passages = _sections_to_passages(sections)
    if not passages:
        return []

    return retrieve(query, passages, top_k=top_k)


# ── Persistent index management ───────────────────────────────────────

def build_persistent_index(
    act_codes: Optional[List[str]] = None,
    force: bool = False,
    granularity: str = "window",
) -> Dict:
    """
    Build BM25 + FAISS indexes and write them to FAISS_INDEX_PATH.

    granularity : "window" (default) splits each section into ~1800-character
        windows so the whole text is embedded; on 16 long-section queries it
        raised MRR from 0.55 to 0.65 over "section". "section" indexes one
        passage per section, so only the first 512 tokens of a long section are
        embedded. "chunk" indexes each RetrievalChunk (short subsection pieces);
        on the dev set it scored lower than "section".

    Parameters
    ----------
    act_codes : list[str], optional
        Limit to specific acts (e.g. ['BNS', 'BNSS', 'BSA']).
        Defaults to all sections.
    force : bool
        Rebuild even if the index already exists on disk.

    Returns
    -------
    dict  { success, section_count, index_path, errors[] }
    """
    from django.conf import settings
    from ai.embeddings.encoder import get_encoder
    from ai.embeddings.indexer import build_index, index_exists
    from ai.retrieval.bm25_index import BM25Index, reset_bm25_cache
    from ai.retrieval.faiss_retriever import reset_faiss_cache
    from ai.retrieval.hybrid_retriever import _sections_to_passages
    from apps.legal_sources.models import Section

    index_path = getattr(settings, "FAISS_INDEX_PATH", "")
    errors = []

    if not index_path:
        errors.append("FAISS_INDEX_PATH is not configured in settings.")
        return {"success": False, "section_count": 0, "index_path": "", "errors": errors}

    if index_exists(index_path) and not force:
        return {
            "success": True,
            "section_count": 0,
            "index_path": index_path,
            "errors": [],
            "message": "Index already exists. Use force=True to rebuild.",
        }

    # Load sections from DB
    qs = Section.objects.select_related("act")
    if act_codes:
        qs = qs.filter(act__code__in=[a.upper() for a in act_codes])

    sections = list(qs)
    if not sections:
        errors.append("No sections found in the database. Run ingest_legal_sources.py first.")
        return {"success": False, "section_count": 0, "index_path": index_path, "errors": errors}

    # In "chunk" mode, index chunks where they exist; a section with no
    # chunks is indexed as one whole-section passage.
    from apps.legal_sources.models import RetrievalChunk
    from ai.retrieval.hybrid_retriever import _chunks_to_passages
    section_ids = [s.id for s in sections]
    chunks = []
    if granularity == "chunk":
        chunks = list(
            RetrievalChunk.objects
            .filter(section_id__in=section_ids)
            .select_related("section", "section__act")
            .order_by("section_id", "chunk_index")
        )
    chunked_ids = {c.section_id for c in chunks}
    if granularity == "window":
        from ai.retrieval.hybrid_retriever import _sections_to_window_passages
        passages = _sections_to_window_passages(sections)
    else:
        passages = _chunks_to_passages(chunks)
        passages += _sections_to_passages([s for s in sections if s.id not in chunked_ids])
    logger.info(
        "Building persistent index: %d passages (%d chunks, %d sections without chunks) ...",
        len(passages), len(chunks), len(sections) - len(chunked_ids),
    )

    # Build FAISS index
    encoder = get_encoder()
    faiss_ok = build_index(passages, encoder, index_path, batch_size=64)

    # Build BM25 index
    bm25 = BM25Index()
    bm25.build(passages)
    bm25_ok = bm25.save(index_path) if bm25.is_ready else False

    # Mark sections as indexed in the DB
    if faiss_ok or bm25_ok:
        Section.objects.filter(id__in=section_ids).update(indexed=True)
        # Chunk rows are "indexed" only when the chunk-level index is live
        RetrievalChunk.objects.filter(section_id__in=section_ids).update(
            indexed=(granularity == "chunk"),
            embedding_model=getattr(settings, "EMBEDDING_MODEL", "") or "",
        )

    # Clear caches so next query reloads from disk
    reset_bm25_cache()
    reset_faiss_cache()

    result = {
        "success":       faiss_ok or bm25_ok,
        "section_count": len(passages),
        "index_path":    index_path,
        "faiss_built":   faiss_ok,
        "bm25_built":    bm25_ok,
        "errors":        errors,
    }

    if not faiss_ok:
        result["errors"].append(
            "FAISS index not built (faiss-cpu may not be installed). "
            "BM25-only retrieval will be used."
        )
    return result


def search_persistent_index(
    query: str,
    act_codes: Optional[List[str]] = None,
    top_k: int = 10,
    rerank: Optional[bool] = None,
) -> List[Dict]:
    """
    Query the on-disk persistent index.

    rerank : None uses the RERANKER_MODEL setting; False skips re-ranking.

    Falls back to in-memory BM25-only if the FAISS index is missing.
    """
    from django.conf import settings
    from ai.embeddings.indexer import index_exists
    from ai.retrieval.hybrid_retriever import retrieve_from_db
    from ai.retrieval.query_expansion import expand_query, has_devanagari

    # Hindi / Hinglish words are mapped to the English terms used in the Acts.
    # English queries pass through unchanged.
    original = query
    expanded = expand_query(original)
    query = expanded

    index_path = getattr(settings, "FAISS_INDEX_PATH", "")

    if not index_path or not index_exists(index_path):
        logger.info(
            "Persistent index not found — falling back to in-memory retrieval."
        )
        return retrieve_from_db(query, act_codes=act_codes, top_k=top_k)

    # FAISS retriever loads from disk on first call
    from ai.retrieval.faiss_retriever import get_faiss_retriever
    from ai.retrieval.bm25_index import BM25Index
    from ai.retrieval.hybrid_retriever import _minmax_normalise, aggregate_to_sections

    faiss = get_faiss_retriever()
    bm25  = BM25Index.load(index_path)

    def score_maps(q: str):
        """Per-passage BM25 scores and min-max scaled dense scores for q."""
        vec: Dict = {}
        bm: Dict = {}
        if faiss and faiss.is_ready:
            for passage, score in faiss.query(q, top_k=len(faiss.passages)):
                vec[passage["id"]] = score
        if bm25 and bm25.is_ready:
            for passage, score in bm25.query(q, top_k=len(bm25.passages)):
                bm[passage["id"]] = score
        return bm, _minmax_normalise(vec)

    # Devanagari queries also search the separate Hindi index (official Hindi
    # text). English and Hinglish queries never reach it.
    hindi = None
    if has_devanagari(original) and getattr(settings, "HINDI_RETRIEVAL_ENABLED", True):
        from ai.retrieval.hindi_index import get_hindi_index
        hindi = get_hindi_index()

    if hindi is not None:
        original_maps = _score_maps_with_hindi(original, faiss, bm25, hindi)
        if expanded == original:
            bm25_map, vector_map = original_maps
        else:
            # Hindi keys are 0 on the expanded (English-terms) side.
            bm25_map, vector_map = _average_score_maps(original_maps, score_maps(expanded))
    elif expanded == original:
        bm25_map, vector_map = score_maps(original)
    elif has_devanagari(original):
        # The dense model reads Devanagari, so keep its signal and add the
        # English terms. On the 12-query Devanagari set this beat either alone.
        bm25_map, vector_map = _average_score_maps(score_maps(original), score_maps(expanded))
    else:
        # Romanised Hindi means little to the model, so search the expanded
        # query only; averaging in the plain query lowers MRR (0.63 to 0.29).
        bm25_map, vector_map = score_maps(expanded)

    # Filter by act if requested
    all_passages = faiss.passages if faiss else (bm25.passages if bm25 else [])
    if hindi is not None:
        all_passages = list(all_passages) + list(hindi.passages)
    if act_codes:
        upper = [a.upper() for a in act_codes]
        all_passages = [p for p in all_passages if p.get("act_code", "") in upper]

    passage_by_id = {p["id"]: p for p in all_passages}

    # One result per section (best chunk wins); whole-section passages pass through.
    results = aggregate_to_sections(bm25_map, vector_map, passage_by_id)

    results.sort(key=lambda r: r["combined_score"], reverse=True)
    # The re-ranker lowered MRR on Hindi queries (Hinglish 0.60 -> 0.57,
    # Devanagari 0.76 -> 0.59), so queries that needed Hindi expansion keep the
    # first-stage order.
    if rerank is not False and expanded == original:
        results = _maybe_rerank(query, results, top_k)
    return results[:top_k]


def merge_ranked(result_lists: List[List[Dict]], top_k: int = 10, k: int = 60,
                 labels: Optional[List[str]] = None) -> List[Dict]:
    """
    Merge several ranked result lists (one section per object_id) by reciprocal
    rank fusion. Each merged result is the best-scoring copy and carries
    `matched_by`, the labels of the lists that returned it. Used to combine the
    Devanagari path (Hindi BM25 + Hindi index + glossary) with the English path.
    """
    labels = labels or [str(i) for i in range(len(result_lists))]
    fused: Dict = {}
    for label, results in zip(labels, result_lists):
        for rank, r in enumerate(results, start=1):
            key = r.get("object_id")
            slot = fused.setdefault(key, {"rrf": 0.0, "best": r, "by": []})
            slot["rrf"] += 1.0 / (k + rank)
            slot["by"].append(label)
            if r.get("combined_score", 0.0) > slot["best"].get("combined_score", 0.0):
                slot["best"] = r
    merged = []
    for slot in sorted(fused.values(), key=lambda s: s["rrf"], reverse=True):
        item = dict(slot["best"])
        item["matched_by"] = slot["by"]
        item["fusion_score"] = round(slot["rrf"], 6)
        merged.append(item)
    return merged[:top_k]


def search_bilingual(hindi_query: str, english_query: str, act_codes: Optional[List[str]] = None,
                     top_k: int = 10, rerank: Optional[bool] = None) -> List[Dict]:
    """
    Run the Devanagari path on `hindi_query` and the English path on
    `english_query`, then merge the two ranked lists. If one query is empty or
    both are the same, this is a plain search.
    """
    hindi_query = (hindi_query or "").strip()
    english_query = (english_query or "").strip()
    if not english_query or english_query == hindi_query:
        return search_persistent_index(hindi_query or english_query, act_codes=act_codes,
                                       top_k=top_k, rerank=rerank)
    if not hindi_query:
        return search_persistent_index(english_query, act_codes=act_codes, top_k=top_k, rerank=rerank)
    depth = max(top_k * 2, 20)
    hi = search_persistent_index(hindi_query, act_codes=act_codes, top_k=depth, rerank=False)
    en = search_persistent_index(english_query, act_codes=act_codes, top_k=depth, rerank=rerank)
    return merge_ranked([hi, en], top_k=top_k, labels=["hindi", "english"])


def _score_maps_with_hindi(q: str, faiss, bm25, hindi):
    """
    BM25 and dense maps of q over the English and the Hindi passages together.
    Raw cosine scores are min-max normalised once over the merged map, and raw
    BM25 scores are divided by the joint maximum, so neither index's best hit
    is forced to 1.0 on its own. The query is encoded once.
    """
    from ai.retrieval.hybrid_retriever import _minmax_normalise

    vec: Dict = {}
    raw_bm: Dict = {}
    qvec = None
    if faiss and faiss.is_ready:
        qvec = faiss.encode_query(q)
        for passage, score in faiss.query(q, top_k=len(faiss.passages), query_vec=qvec):
            vec[passage["id"]] = score
    if hindi.faiss is not None and hindi.faiss.is_ready:
        if qvec is None:
            qvec = hindi.faiss.encode_query(q)
        for passage, score in hindi.faiss.query(q, top_k=len(hindi.faiss.passages), query_vec=qvec):
            vec[passage["id"]] = score
    for index in (bm25, hindi.bm25):
        if index is not None and index.is_ready:
            for passage, score in index.query(q, top_k=len(index.passages), normalise=False):
                raw_bm[passage["id"]] = score
    top = max(raw_bm.values(), default=0.0)
    top = top if top > 0 else 1.0
    return {k: v / top for k, v in raw_bm.items()}, _minmax_normalise(vec)


def build_hindi_index(force: bool = False) -> Dict:
    """
    Build the separate Hindi BM25 + FAISS index in HINDI_INDEX_PATH from
    sections whose Hindi status is verified. Never touches FAISS_INDEX_PATH
    or Section.indexed (that flag means the English index).
    """
    import shutil
    from pathlib import Path
    from django.conf import settings
    from ai.embeddings.encoder import get_encoder
    from ai.embeddings.indexer import build_index, index_exists
    from ai.retrieval.bm25_index import BM25Index
    from ai.retrieval.hindi_index import reset_hindi_cache
    from ai.retrieval.hybrid_retriever import _split_windows
    from apps.legal_sources.models import HindiStatus, Section

    path = getattr(settings, "HINDI_INDEX_PATH", "")
    if not path:
        return {"success": False, "errors": ["HINDI_INDEX_PATH is not configured."]}
    if Path(path).resolve() == Path(getattr(settings, "FAISS_INDEX_PATH", "")).resolve():
        return {"success": False, "errors": ["HINDI_INDEX_PATH must differ from FAISS_INDEX_PATH."]}
    if index_exists(path) and not force:
        return {"success": True, "message": "Hindi index already exists. Use force to rebuild.",
                "index_path": path, "errors": []}

    sections = list(
        Section.objects.select_related("act")
        .filter(hindi_status=HindiStatus.VERIFIED).exclude(text_hi="")
        .order_by("id")
    )
    passages = []
    for s in sections:
        header = f"धारा {s.section_number}"
        if s.title_hi:
            header += f": {s.title_hi}"
        snippet = s.retrieval_text()[:400]
        for i, w in enumerate(_split_windows(s.text_hi, HINDI_WINDOW_CHARS - len(header) - 1)):
            passages.append({
                "id":                  f"hw{s.id}_{i}",
                "section_id":          s.id,
                "window_index":        i,
                "result_type":         "section",
                "text":                f"{header}\n{w}",
                "section_snippet":     snippet,
                "act_code":            s.act.code,
                "reference":           s.full_reference,
                "heading":             s.heading,
                "source_url":          s.source_url,
                "verification_status": s.verification_status,
                "lang":                "hi",
            })
    if not passages:
        return {"success": False, "section_count": 0, "index_path": path,
                "errors": ["No verified Hindi sections to index."]}

    tmp = Path(path).with_name(Path(path).name + "_building")
    if tmp.exists():
        shutil.rmtree(tmp)
    tmp.mkdir(parents=True)
    encoder = get_encoder()
    faiss_ok = build_index(passages, encoder, str(tmp), batch_size=32)
    bm25 = BM25Index(tokeniser="hi")
    bm25.build(passages)
    bm25_ok = bm25.save(str(tmp)) if bm25.is_ready else False
    if not bm25_ok:
        shutil.rmtree(tmp, ignore_errors=True)
        return {"success": False, "errors": ["Hindi BM25 index not built (rank-bm25 missing?)."]}
    if Path(path).exists():
        shutil.rmtree(path)
    tmp.rename(path)
    reset_hindi_cache()

    max_tokens = None
    tokenizer = getattr(getattr(encoder, "_model", None), "tokenizer", None)
    if tokenizer is not None:
        max_tokens = max(len(tokenizer(p["text"])["input_ids"]) for p in passages)
    result = {
        "success": True,
        "section_count": len(sections),
        "passage_count": len(passages),
        "window_chars": HINDI_WINDOW_CHARS,
        "max_window_tokens": max_tokens,
        "index_path": path,
        "faiss_built": faiss_ok,
        "bm25_built": bm25_ok,
        "errors": [] if faiss_ok else ["FAISS index not built; Hindi search is BM25-only."],
    }
    if max_tokens and max_tokens > 500:
        result["errors"].append(
            f"A Hindi window has {max_tokens} tokens (> 500): halve HINDI_WINDOW_CHARS and rebuild.")
    return result


# Devanagari costs more tokens per character than English in bge-m3, so the
# Hindi windows are half the English 1800 characters. build_hindi_index reports
# the largest window in tokens; above 500 the value must be halved.
HINDI_WINDOW_CHARS = 900


def attach_hindi(results: List[Dict]) -> List[Dict]:
    """
    Add title_hi, snippet_hi and hindi_status to search results whose section
    has verified Hindi text (one query). Other results are left unchanged.
    """
    from apps.legal_sources.models import HindiStatus, Section

    ids = [r.get("object_id") for r in results if r.get("result_type", "section") == "section"]
    rows = Section.objects.filter(id__in=ids, hindi_status=HindiStatus.VERIFIED).exclude(
        text_hi="").only("id", "title_hi", "text_hi", "hindi_status")
    by_id = {s.id: s for s in rows}
    for r in results:
        s = by_id.get(r.get("object_id"))
        if s is None:
            continue
        snippet = s.text_hi[:300]
        r["title_hi"] = s.title_hi
        r["snippet_hi"] = snippet + ("…" if len(s.text_hi) > 300 else "")
        r["hindi_status"] = s.hindi_status
    return results


def _average_score_maps(a, b):
    """
    Average two (bm25_map, vector_map) pairs over the union of passages; a
    passage missing from one map counts as 0 there.
    """
    def mean(x: Dict, y: Dict) -> Dict:
        return {k: (x.get(k, 0.0) + y.get(k, 0.0)) / 2.0 for k in set(x) | set(y)}

    return mean(a[0], b[0]), mean(a[1], b[1])


def warm_up_models() -> None:
    """
    Load the embedding model, both indexes and the re-ranker into memory by
    running one search. Called in the background when the server starts, so
    the first user request does not pay the model-loading time.
    """
    import time

    started = time.time()
    search_persistent_index("punishment for theft of movable property", top_k=3)
    try:
        from ai.retrieval.hindi_index import get_hindi_index
        get_hindi_index()
    except Exception as exc:  # the Hindi index is optional
        logger.warning("Hindi index warm-up failed: %s", exc)
    logger.info("Retrieval models warmed up in %.1fs", time.time() - started)


def _maybe_rerank(query: str, results: List[Dict], top_k: int) -> List[Dict]:
    """
    Re-rank the top candidates with the configured cross-encoder.
    Returns the input unchanged when no re-ranker is configured.
    """
    from django.conf import settings
    from ai.retrieval.reranker import get_reranker, rerank_results
    from apps.legal_sources.models import Section

    scorer = get_reranker()
    if scorer is None or not results:
        return results

    candidates = max(int(getattr(settings, "RERANK_CANDIDATES", 20)), top_k)
    head = results[:candidates]
    ids = [r["object_id"] for r in head if r.get("result_type") == "section"]
    sections = Section.objects.in_bulk(ids)

    def text_for(r: Dict) -> str:
        # Prefer the window that matched the query: the re-ranker reads only
        # ~512 tokens, and the start of a long section may not contain the answer.
        if r.get("matched_text"):
            return r["matched_text"]
        s = sections.get(r.get("object_id"))
        return s.retrieval_text() if s is not None else r.get("snippet", "")

    return rerank_results(
        query, results, text_for, scorer,
        candidates=candidates,
        blend=float(getattr(settings, "RERANK_BLEND", 1.0)),
    )
