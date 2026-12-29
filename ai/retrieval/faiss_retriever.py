"""
ai.retrieval.faiss_retriever
─────────────────────────────
Query a FAISS index for the top-k semantically similar passages.

Depends on:
  - A FAISS index built by ai.embeddings.indexer.build_index()
  - The same EmbeddingEncoder used during indexing

When FAISS is not installed or the index has not been built, every query
returns an empty list so the hybrid retriever falls back to BM25-only.
"""

import logging
from typing import Dict, List, Optional, Tuple

import numpy as np

logger = logging.getLogger(__name__)


class FAISSRetriever:
    """
    Wraps a loaded FAISS index and encoder for similarity search.

    Parameters
    ----------
    index : faiss.Index
        Loaded FAISS index (from ai.embeddings.indexer.load_index).
    passages : list[dict]
        Parallel metadata list aligned with the index vectors.
    encoder : EmbeddingEncoder
        Encoder used to convert query text to a vector.
    """

    def __init__(self, index, passages: List[Dict], encoder):
        self._index    = index
        self.passages  = passages
        self._encoder  = encoder

    def query(
        self,
        query_text: str,
        top_k: int = 10,
        query_vec=None,
    ) -> List[Tuple[Dict, float]]:
        """
        Return the top-k most similar passages to the query text.

        query_vec : optional precomputed encoding of query_text (from
        encode_query), so one query can search two indexes with one encode.

        Returns
        -------
        list of (passage_dict, normalised_score) tuples, sorted descending.
        Scores are cosine similarity values in [0, 1] (index uses inner
        product on L2-normalised vectors).
        """
        if self._index is None or not self.passages:
            return []

        try:
            vec = query_vec if query_vec is not None else self.encode_query(query_text)

            # FAISS search: distances are inner products (higher = better)
            k = min(top_k, len(self.passages))
            distances, indices = self._index.search(vec, k)    # (1, k)

            results = []
            for dist, idx in zip(distances[0], indices[0]):
                if idx < 0 or idx >= len(self.passages):
                    continue
                # Clamp to [0,1]: IP on unit vectors is cosine ∈ [-1,1]
                score = float(max(0.0, min(1.0, dist)))
                results.append((self.passages[idx], score))

            results.sort(key=lambda x: x[1], reverse=True)
            return results

        except Exception as exc:
            logger.error("FAISS query failed: %s", exc)
            return []

    def encode_query(self, query_text: str):
        """L2-normalised float32 query vector, shape (1, dim)."""
        vec = self._encoder.encode([query_text])           # (1, dim)
        norm = np.linalg.norm(vec)
        if norm > 0:
            vec = vec / norm
        return vec.astype(np.float32)

    @property
    def is_ready(self) -> bool:
        return self._index is not None and len(self.passages) > 0

    def __len__(self) -> int:
        return len(self.passages)


# ── Module-level singleton ─────────────────────────────────────────────

_retriever_cache: Optional[FAISSRetriever] = None


def get_faiss_retriever(force_reload: bool = False) -> Optional[FAISSRetriever]:
    """
    Return the module-level FAISSRetriever singleton, loading from disk
    if necessary.

    Returns None if FAISS is unavailable or the index has not been built.
    """
    global _retriever_cache

    if _retriever_cache is not None and not force_reload:
        return _retriever_cache

    try:
        from django.conf import settings
        index_path = getattr(settings, "FAISS_INDEX_PATH", "")
    except Exception:
        return None

    if not index_path:
        return None

    from ai.embeddings.indexer import load_index
    from ai.embeddings.encoder import get_encoder

    index, passages = load_index(index_path)
    if index is None:
        return None

    encoder = get_encoder()
    _retriever_cache = FAISSRetriever(index=index, passages=passages, encoder=encoder)
    logger.info("FAISSRetriever ready: %d passages.", len(passages))
    return _retriever_cache


def reset_faiss_cache():
    """Clear the singleton (used in tests)."""
    global _retriever_cache
    _retriever_cache = None
