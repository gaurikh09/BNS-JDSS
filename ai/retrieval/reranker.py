"""
ai.retrieval.reranker
──────────────────────
Cross-encoder re-ranking of the top candidates from hybrid retrieval.

A bi-encoder (BGE-M3) embeds the query and each section separately, which is
fast but coarse. A cross-encoder reads the query and one section together and
scores the pair, which is slower but usually ranks closer to relevance. It is
applied only to the few top candidates.

Configuration (Django settings / .env)
--------------------------------------
RERANKER_MODEL      HuggingFace model id, e.g. BAAI/bge-reranker-v2-m3.
                    Empty string disables re-ranking.
RERANK_CANDIDATES   How many top results to re-rank (default 20).
RERANK_BLEND        Weight of the re-ranker in the final score, 0 to 1
                    (default 1.0 = re-ranker decides the order).

The model is never downloaded unless RERANKER_MODEL is set.
"""

import logging
import math
from collections import OrderedDict
from typing import Callable, Dict, List, Optional, Sequence

logger = logging.getLogger(__name__)

MAX_LENGTH = 512  # tokens per (query, passage) pair
LOAD_RETRY_SECONDS = 300  # after a failed load, wait this long before retrying


class CrossEncoderReranker:
    """Lazy-loading wrapper around sentence_transformers.CrossEncoder."""

    def __init__(self, model_name: str, device: Optional[str] = None,
                 max_length: int = MAX_LENGTH, quantize: bool = False):
        self.model_name = model_name
        self.device = device
        self.max_length = max_length
        # Dynamic int8 quantization of the linear layers: smaller and faster on
        # CPU, with a small change in scores. Ignored on GPU.
        self.quantize = quantize
        self._model = None
        self._load_failed_at = None
        # (query, passage) -> score. The same pair recurs when a query is
        # repeated or candidate lists overlap, and each pair costs ~0.6 s on CPU.
        self._cache: "OrderedDict[tuple, float]" = OrderedDict()
        self._cache_size = 4096

    def _load(self):
        if self._model is not None:
            return
        import time

        if self._load_failed_at is not None:
            waited = time.monotonic() - self._load_failed_at
            if waited < LOAD_RETRY_SECONDS:
                raise RuntimeError(
                    f"re-ranker unavailable: loading failed {waited:.0f}s ago "
                    f"(next attempt after {LOAD_RETRY_SECONDS}s)"
                )
        try:
            self._load_model()
        except Exception:
            # Loading can fail for lack of memory. Without this, every query
            # would pay for another failed load attempt.
            self._load_failed_at = time.monotonic()
            raise
        self._load_failed_at = None

    def _load_model(self):
        try:
            from sentence_transformers import CrossEncoder
        except ImportError as exc:
            raise RuntimeError(
                "sentence-transformers is not installed. "
                "Run: pip install sentence-transformers"
            ) from exc
        logger.info("Loading re-ranker model: %s", self.model_name)
        import torch
        from ai.embeddings.encoder import _gpu_fp16_enabled

        device = self.device or ("cuda" if torch.cuda.is_available() else "cpu")
        model_kwargs = {}
        if str(device).startswith("cuda") and _gpu_fp16_enabled():
            model_kwargs["dtype"] = torch.float16  # half the GPU memory
        self._model = CrossEncoder(
            self.model_name, device=device, max_length=self.max_length,
            model_kwargs=model_kwargs or None,
        )
        if self.quantize:
            import torch

            if str(self._model.model.device) == "cpu":
                self._model.model = torch.quantization.quantize_dynamic(
                    self._model.model, {torch.nn.Linear}, dtype=torch.qint8,
                )
                logger.info("Re-ranker quantized to int8 for CPU")

    def score(self, query: str, passages: Sequence[str], batch_size: int = 8) -> List[float]:
        """Return one relevance score in [0, 1] per passage."""
        if not passages:
            return []
        keys = [(query, p) for p in passages]
        todo = [k for k in dict.fromkeys(keys) if k not in self._cache]
        if todo:
            self._load()
            import torch

            # CrossEncoder.predict applies a sigmoid by default. Ask for raw
            # logits and apply the sigmoid once here, so the score is not
            # squashed twice.
            logits = self._model.predict(
                todo, batch_size=batch_size, show_progress_bar=False,
                activation_fn=torch.nn.Identity(),
            )
            fresh = {k: _sigmoid(float(x)) for k, x in zip(todo, logits)}
        else:
            fresh = {}
        # Read every score before the cache is trimmed, so a call with more
        # pairs than the cache holds still returns all of its scores.
        scores = [fresh[k] if k in fresh else self._cache[k] for k in keys]
        self._cache.update(fresh)
        for k in keys:
            self._cache.move_to_end(k)
        while len(self._cache) > self._cache_size:
            self._cache.popitem(last=False)
        return scores


def _sigmoid(x: float) -> float:
    # Stable for large positive and negative inputs
    if x >= 0:
        return 1.0 / (1.0 + math.exp(-x))
    e = math.exp(x)
    return e / (1.0 + e)


# ── Factory ───────────────────────────────────────────────────────────

_reranker_cache: Optional[CrossEncoderReranker] = None
_reranker_cache_key: Optional[str] = None


def get_reranker() -> Optional[CrossEncoderReranker]:
    """Return the configured re-ranker, or None when re-ranking is disabled."""
    global _reranker_cache, _reranker_cache_key
    try:
        from django.conf import settings
        name = getattr(settings, "RERANKER_MODEL", "") or ""
    except Exception:
        settings, name = None, ""
    if not name:
        return None
    from ai.embeddings.encoder import _retrieval_device

    quantize = bool(getattr(settings, "RERANKER_QUANTIZE", False))
    device = _retrieval_device()
    key = f"{name}|{quantize}|{device}"
    if _reranker_cache is None or _reranker_cache_key != key:
        _reranker_cache = CrossEncoderReranker(name, device=device, quantize=quantize)
        _reranker_cache_key = key
    return _reranker_cache


def reset_reranker_cache() -> None:
    global _reranker_cache, _reranker_cache_key
    _reranker_cache = None
    _reranker_cache_key = None


# ── Re-ranking ────────────────────────────────────────────────────────

def rerank_results(
    query: str,
    results: List[Dict],
    text_for: Callable[[Dict], str],
    scorer,
    candidates: int = 20,
    blend: float = 1.0,
) -> List[Dict]:
    """
    Re-order the first `candidates` results with a cross-encoder.

    Parameters
    ----------
    results    Hybrid-search results, best first.
    text_for   Maps a result dict to the passage text shown to the model.
    scorer     Object with .score(query, passages) -> list[float] in [0, 1].
    candidates How many top results are re-ranked. The rest keep their order
               and stay below the re-ranked ones.
    blend      Weight of the re-ranker score; (1 - blend) keeps the first-stage
               score. 1.0 means the re-ranker alone decides the order.

    Each re-ranked result gets `first_stage_score` and `rerank_score`, and its
    `combined_score` becomes the blended score. If scoring fails, the original
    order is returned unchanged.
    """
    if not results or candidates <= 0:
        return results
    blend = min(max(float(blend), 0.0), 1.0)
    head, tail = results[:candidates], results[candidates:]
    try:
        scores = scorer.score(query, [text_for(r) for r in head])
    except Exception as exc:
        logger.warning("Re-ranking failed, keeping first-stage order: %s", exc)
        return results

    reranked = []
    for r, s in zip(head, scores):
        r = dict(r)
        r["first_stage_score"] = r.get("combined_score", 0.0)
        r["rerank_score"] = round(s, 6)
        r["combined_score"] = round(
            blend * s + (1.0 - blend) * r["first_stage_score"], 6
        )
        reranked.append(r)
    reranked.sort(key=lambda r: r["combined_score"], reverse=True)
    return reranked + tail
