"""
ai.retrieval.hybrid_retriever
──────────────────────────────
Combines BM25 keyword scores and FAISS vector scores into a single
ranked result list.

Scoring
-------
combined = α × bm25_norm + (1 − α) × vector_norm

  α = BM25_WEIGHT  (default 0.1)

When the FAISS index is unavailable, α = 1.0 (BM25-only).
When BM25 is unavailable, α = 0.0 (vector-only).

Result schema (dict per item)
------------------------------
{
    "result_type":          "section" | "judgment",
    "object_id":            int,
    "act_code":             str,
    "reference":            str,       # e.g. "Section 303, BNS, 2023"
    "heading":              str,
    "snippet":              str,       # first 300 chars of statutory_text
    "source_url":           str,
    "verification_status":  str,
    "is_authoritative":     bool,
    "bm25_score":           float | None,
    "vector_score":         float | None,
    "combined_score":       float,
}

Source traceability
-------------------
Every result carries verification_status so the caller can decide whether
to treat it as authoritative.  UNVERIFIED and EXTRACTED results are always
labelled accordingly — the retriever never promotes them silently.
"""

import logging
from typing import Dict, List, Optional

logger = logging.getLogger(__name__)

# Tuned with scripts/tune_hybrid_weight.py: alpha chosen on a 26-query dev set,
# then confirmed on a separate 34-query held-out set (MRR 0.715 -> 0.799).
BM25_WEIGHT   = 0.1    # relative weight of BM25 score
VECTOR_WEIGHT = 0.9    # relative weight of vector score
SNIPPET_LEN   = 350    # characters of text to include in snippet


def _minmax_normalise(score_map: Dict) -> Dict:
    """
    Rescale scores to [0, 1] (best hit = 1.0, worst = 0.0).

    BM25 scores are already divided by their maximum, but raw cosine scores
    from a dense model sit in a narrow band (e.g. 0.4 to 0.65). Without
    rescaling, BM25 dominates the fused score regardless of the weights.
    """
    if not score_map:
        return score_map
    lo = min(score_map.values())
    hi = max(score_map.values())
    if hi - lo < 1e-9:
        return {k: 1.0 for k in score_map}
    return {k: (v - lo) / (hi - lo) for k, v in score_map.items()}


def _make_result(passage: Dict, bm25_score: Optional[float], vector_score: Optional[float]) -> Dict:
    """Construct a result dict from a passage metadata entry and scores."""
    α = BM25_WEIGHT if bm25_score is not None else 0.0
    β = VECTOR_WEIGHT if vector_score is not None else 0.0

    # Normalise weights so they sum to 1
    total = α + β
    if total == 0:
        combined = 0.0
    else:
        combined = (
            (α / total) * (bm25_score or 0.0)
            + (β / total) * (vector_score or 0.0)
        )

    text     = passage.get("text", "")
    snippet  = text[:SNIPPET_LEN].rstrip() + ("…" if len(text) > SNIPPET_LEN else "")
    vs       = passage.get("verification_status", "EXTRACTED")
    is_auth  = vs == "HUMAN_REVIEWED"

    return {
        "result_type":         passage.get("result_type", "section"),
        "object_id":           passage.get("id"),
        "act_code":            passage.get("act_code", ""),
        "reference":           passage.get("reference", ""),
        "heading":             passage.get("heading", ""),
        "snippet":             snippet,
        "source_url":          passage.get("source_url", ""),
        "verification_status": vs,
        "is_authoritative":    is_auth,
        "bm25_score":          bm25_score,
        "vector_score":        vector_score,
        "combined_score":      round(combined, 6),
        "matched_text":        passage.get("matched_text", ""),
    }


def _sections_to_passages(sections) -> List[Dict]:
    """
    Convert a Django Section queryset (or list) to the passage dict format
    used by the retrieval indices.
    """
    passages = []
    for s in sections:
        passages.append({
            "id":                  s.id,
            "result_type":         "section",
            "text":                s.retrieval_text(),
            "act_code":            s.act.code,
            "reference":           s.full_reference,
            "heading":             s.heading,
            "source_url":          s.source_url,
            "verification_status": s.verification_status,
        })
    return passages


def _chunks_to_passages(chunks) -> List[Dict]:
    """
    Convert RetrievalChunk rows (with section and act preloaded) to passages.

    Each chunk is a separate passage so a short, specific chunk is not
    diluted by the rest of a long section. Every passage carries
    `section_id`, so search results can be aggregated back to sections.
    """
    passages = []
    for c in chunks:
        s = c.section
        passages.append({
            "id":                  f"c{c.id}",
            "section_id":          s.id,
            "chunk_id":            c.id,
            "result_type":         "section",
            "text":                c.chunk_text,
            "section_snippet":     s.retrieval_text()[:400],
            "act_code":            s.act.code,
            "reference":           s.full_reference,
            "heading":             s.heading,
            "source_url":          s.source_url,
            "verification_status": s.verification_status,
        })
    return passages


WINDOW_CHARS = 1800  # about 450 tokens, inside the embedding model's 512-token limit


def _split_windows(text: str, max_chars: int) -> List[str]:
    """
    Split text into consecutive windows of at most max_chars, breaking at line
    boundaries. The wording is never changed. A single line longer than
    max_chars is cut at the limit.
    """
    text = (text or "").strip()
    if len(text) <= max_chars:
        return [text]
    windows, current = [], ""
    for line in text.split("\n"):
        while len(line) > max_chars:
            if current:
                windows.append(current.strip())
                current = ""
            windows.append(line[:max_chars].strip())
            line = line[max_chars:]
        if current and len(current) + len(line) + 1 > max_chars:
            windows.append(current.strip())
            current = ""
        current += line + "\n"
    if current.strip():
        windows.append(current.strip())
    return windows


def _sections_to_window_passages(sections, max_chars: int = WINDOW_CHARS) -> List[Dict]:
    """
    One passage per window of each section, so text beyond the embedding
    model's input limit (often the punishment clause of a long section) is
    still indexed. Every window starts with the section header and carries
    `section_id`, so results aggregate back to sections.
    """
    passages = []
    for s in sections:
        header = f"Section {s.section_number}"
        if s.heading:
            header += f": {s.heading}"
        body = s.statutory_text
        if s.punishment:
            body = f"{body}\nPunishment: {s.punishment}"
        snippet = s.retrieval_text()[:400]
        for i, w in enumerate(_split_windows(body, max_chars - len(header) - 1)):
            passages.append({
                "id":                  f"w{s.id}_{i}",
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
            })
    return passages


def aggregate_to_sections(bm25_map: Dict, vector_map: Dict, passage_by_id: Dict) -> List[Dict]:
    """
    Merge per-passage scores into one result per section.

    A section's score is the best score among its chunks (max-pooling), so
    the result is the section whose single best chunk matches the query.
    Passages without `section_id` (whole-section passages) pass through.
    """
    best: Dict = {}
    for pid in set(bm25_map) | set(vector_map):
        p = passage_by_id.get(pid)
        if p is None:
            continue
        sid = p.get("section_id", p["id"])
        entry = best.setdefault(sid, {"p": p, "bm25": None, "vec": None, "rank": -1.0})
        b, v = bm25_map.get(pid), vector_map.get(pid)
        if b is not None and (entry["bm25"] is None or b > entry["bm25"]):
            entry["bm25"] = b
        if v is not None and (entry["vec"] is None or v > entry["vec"]):
            entry["vec"] = v
        # Show the chunk that matched best as the representative passage
        chunk_rank = (b or 0.0) * BM25_WEIGHT + (v or 0.0) * VECTOR_WEIGHT
        if chunk_rank > entry["rank"]:
            entry["rank"], entry["p"] = chunk_rank, p
    results = []
    for sid, e in best.items():
        p = dict(e["p"])
        p["id"] = sid
        # The window or chunk that matched best. A re-ranker should read this,
        # not the start of the section, which may be far from the match.
        p["matched_text"] = e["p"].get("text", "")
        if p.get("section_snippet"):
            p["text"] = p["section_snippet"]
        results.append(_make_result(p, e["bm25"], e["vec"]))
    return results


def retrieve(
    query: str,
    passages: List[Dict],
    top_k: int = 10,
    bm25_weight: float = BM25_WEIGHT,
) -> List[Dict]:
    """
    Run hybrid retrieval over a pre-built passage list.

    This is the low-level function used by both the management command
    (which passes all DB sections) and the per-request search view.

    Parameters
    ----------
    query : str
        The search query string.
    passages : list[dict]
        Passage dicts (same format as _sections_to_passages output).
    top_k : int
        Number of results to return.
    bm25_weight : float
        Weight for BM25 scores (vector weight = 1 - bm25_weight).

    Returns
    -------
    list[dict]  Sorted by combined_score descending.
    """
    if not passages:
        return []

    # ── BM25 ──────────────────────────────────────────────────────────
    bm25_map: Dict[int, float] = {}
    try:
        from ai.retrieval.bm25_index import BM25Index
        bm25 = BM25Index()
        bm25.build(passages)
        if bm25.is_ready:
            for passage, score in bm25.query(query, top_k=len(passages)):
                bm25_map[passage["id"]] = score
    except Exception as exc:
        logger.warning("BM25 retrieval failed: %s", exc)

    # ── FAISS vector ───────────────────────────────────────────────────
    vector_map: Dict[int, float] = {}
    try:
        from ai.embeddings.encoder import get_encoder
        from ai.embeddings.indexer import build_index
        import tempfile, os

        encoder = get_encoder()
        # Build a temporary FAISS index from the supplied passages
        with tempfile.TemporaryDirectory() as tmp_dir:
            ok = build_index(passages, encoder, tmp_dir, batch_size=64)
            if ok:
                from ai.embeddings.indexer import load_index
                from ai.retrieval.faiss_retriever import FAISSRetriever
                index, meta = load_index(tmp_dir)
                if index is not None:
                    retriever = FAISSRetriever(index, meta, encoder)
                    for passage, score in retriever.query(query, top_k=len(passages)):
                        vector_map[passage["id"]] = score
    except Exception as exc:
        logger.warning("FAISS retrieval failed (will use BM25-only): %s", exc)

    # ── Merge ──────────────────────────────────────────────────────────
    vector_map = _minmax_normalise(vector_map)
    all_ids = set(bm25_map.keys()) | set(vector_map.keys())

    # If neither worked, return all passages with score 0
    if not all_ids:
        logger.info("Both BM25 and FAISS returned empty — returning all passages unranked.")
        results = [_make_result(p, None, None) for p in passages[:top_k]]
        return results

    results = []
    # Build a lookup from passage id → passage dict
    passage_by_id = {p["id"]: p for p in passages}

    for pid in all_ids:
        p = passage_by_id.get(pid)
        if p is None:
            continue
        results.append(
            _make_result(
                p,
                bm25_map.get(pid),
                vector_map.get(pid),
            )
        )

    results.sort(key=lambda r: r["combined_score"], reverse=True)
    return results[:top_k]


def retrieve_from_db(
    query: str,
    act_codes: Optional[List[str]] = None,
    top_k: int = 10,
) -> List[Dict]:
    """
    Convenience wrapper: loads sections from DB and calls retrieve().

    Parameters
    ----------
    query : str
    act_codes : list[str], optional
        Filter to specific acts (e.g. ['BNS', 'BNSS']).
    top_k : int
    """
    from apps.legal_sources.models import Section

    qs = Section.objects.select_related("act")
    if act_codes:
        qs = qs.filter(act__code__in=[a.upper() for a in act_codes])

    sections = list(qs)
    passages = _sections_to_passages(sections)
    return retrieve(query, passages, top_k=top_k)
