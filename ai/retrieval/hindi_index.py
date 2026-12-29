"""
ai.retrieval.hindi_index
────────────────────────
The separate Hindi (Devanagari) index: BM25 with the Devanagari tokeniser
plus a FAISS index of the same passages, stored in HINDI_INDEX_PATH
(data/faiss_index_hi/). Kept apart from the English index so English BM25
statistics and FAISS files never change.

get_hindi_index() returns None when the directory is absent or empty, so
tests and fresh installs behave exactly as before.
"""
import logging
from dataclasses import dataclass
from pathlib import Path
from typing import List, Optional

logger = logging.getLogger(__name__)


@dataclass
class HindiIndex:
    bm25: object              # BM25Index(tokeniser="hi")
    faiss: Optional[object]   # FAISSRetriever or None
    passages: List[dict]


_cache: Optional[HindiIndex] = None
_loaded = False
_warned = False


def get_hindi_index() -> Optional[HindiIndex]:
    global _cache, _loaded, _warned
    if _loaded:
        return _cache
    try:
        from django.conf import settings
        path = getattr(settings, "HINDI_INDEX_PATH", "")
    except Exception:
        path = ""
    _loaded = True
    from ai.retrieval.bm25_index import BM25_INDEX_FILE
    if not path or not (Path(path) / BM25_INDEX_FILE).is_file():
        _cache = None     # absent or empty directory: behave exactly as before
        return None
    try:
        from ai.retrieval.bm25_index import BM25Index
        bm25 = BM25Index.load(str(path))
        if bm25 is None or not bm25.is_ready:
            _cache = None
            return None
        faiss = None
        from ai.embeddings.indexer import index_exists, load_index
        if index_exists(str(path)):
            from ai.embeddings.encoder import get_encoder
            from ai.retrieval.faiss_retriever import FAISSRetriever
            index, passages = load_index(str(path))
            if index is not None:
                faiss = FAISSRetriever(index=index, passages=passages, encoder=get_encoder())
        _cache = HindiIndex(bm25=bm25, faiss=faiss, passages=bm25.passages)
        logger.info("Hindi index ready: %d passages (dense=%s).", len(bm25.passages), faiss is not None)
    except Exception as exc:  # corrupt files must not break search
        if not _warned:
            logger.warning("Hindi index could not be loaded from %s: %s", path, exc)
            _warned = True
        _cache = None
    return _cache


def reset_hindi_cache() -> None:
    global _cache, _loaded
    _cache = None
    _loaded = False
