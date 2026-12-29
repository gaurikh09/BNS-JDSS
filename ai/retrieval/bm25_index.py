"""
ai.retrieval.bm25_index
────────────────────────
BM25 keyword retrieval over the legal knowledge base.

BM25 is the primary retrieval method when the FAISS vector index has not
yet been built, and always contributes to the hybrid score even when it has.

Design
------
- The index is built in-memory at query time from the Section queryset.
  This is fast enough for the ~30 sections in Phase 2 and scales to a
  few thousand sections without needing a persistent index file.
- For larger corpora (Phase 2+) the index can be persisted to disk via
  save() / load().
- Tokenisation: lowercase, split on non-alphanumeric characters, drop
  stopwords.  No stemming (preserves legal term precision).

Dependencies
------------
    pip install rank-bm25==0.2.2

Graceful fallback: if rank-bm25 is not installed, _available() returns
False and every query returns an empty list — the hybrid retriever then
falls back to vector-only mode.
"""

import logging
import pickle
import re
from pathlib import Path
from typing import Dict, List, Optional, Tuple

logger = logging.getLogger(__name__)

# Minimal English stopword set — keep legal terms like 'not', 'without'
_STOPWORDS = {
    "a", "an", "the", "is", "are", "was", "were", "be", "been", "being",
    "have", "has", "had", "do", "does", "did", "will", "would", "could",
    "should", "may", "might", "shall", "to", "of", "in", "for", "on",
    "with", "at", "by", "from", "as", "into", "through", "and", "or",
    "but", "if", "then", "that", "this", "it", "its", "he", "she",
    "they", "them", "their", "who", "which",
}

BM25_INDEX_FILE = "bm25_index.pkl"


def _available() -> bool:
    try:
        from rank_bm25 import BM25Okapi  # noqa: F401
        return True
    except ImportError:
        return False


def _tokenise(text: str) -> List[str]:
    """Lowercase and split on non-alphanumeric runs, dropping stopwords."""
    tokens = re.split(r"[^a-z0-9]+", text.lower())
    return [t for t in tokens if t and t not in _STOPWORDS]


# ── Devanagari tokeniser (Hindi index only; English is unchanged) ──────

# Hindi function words. No stemming.
_HI_STOPWORDS = {
    "\u0915\u093e", "\u0915\u0940", "\u0915\u0947", "\u092e\u0947\u0902", "\u0938\u0947",
    "\u0915\u094b", "\u0939\u0948", "\u0939\u0948\u0902", "\u0914\u0930", "\u092f\u093e",
    "\u092a\u0930", "\u0915\u093f", "\u091c\u094b", "\u0935\u0939", "\u0907\u0938",
    "\u0909\u0938", "\u0928\u0947", "\u092d\u0940", "\u0924\u094b", "\u090f\u0935\u0902",
    "\u0924\u0925\u093e", "\u0926\u094d\u0935\u093e\u0930\u093e",
}
_DEV_DIGITS = {ord(c): str(i) for i, c in enumerate("\u0966\u0967\u0968\u0969\u096a\u096b\u096c\u096d\u096e\u096f")}
# Homorganic nasal + virama before a consonant of the same varga -> anusvara,
# so that e.g. "\u0926\u0923\u094d\u0921" and "\u0926\u0902\u0921" match.
_NASAL_VARGA = re.compile(
    "\u0919\u094d(?=[\u0915-\u0918])"    # nga + ka-varga
    "|\u091e\u094d(?=[\u091a-\u091d])"   # nya + ca-varga
    "|\u0923\u094d(?=[\u091f-\u0922])"   # nna + Ta-varga
    "|\u0928\u094d(?=[\u0924-\u0927])"   # na + ta-varga
    "|\u092e\u094d(?=[\u092a-\u092d])"   # ma + pa-varga
)
_HI_TOKEN = re.compile("[\u0900-\u0963\u0971-\u097F]+|[a-z0-9]+")


def _tokenise_hi(text: str) -> List[str]:
    """
    Devanagari-aware tokens: NFC, ZWJ/ZWNJ removed, Devanagari digits to
    ASCII, nukta removed, chandrabindu to anusvara, homorganic nasal to
    anusvara. Matras, virama and conjuncts stay inside the token; dandas and
    punctuation separate tokens. Latin text is lowercased.
    """
    import unicodedata
    t = unicodedata.normalize("NFC", text or "")
    t = t.replace("\u200c", "").replace("\u200d", "").translate(_DEV_DIGITS).lower()
    t = unicodedata.normalize("NFD", t).replace("\u093c", "")
    t = unicodedata.normalize("NFC", t).replace("\u0901", "\u0902")
    t = _NASAL_VARGA.sub("\u0902", t)
    return [tok for tok in _HI_TOKEN.findall(t) if tok not in _HI_STOPWORDS and tok not in _STOPWORDS]


_TOKENISERS = {"en": _tokenise, "hi": _tokenise_hi}


class BM25Index:
    """
    Wraps rank-bm25's BM25Okapi with passage metadata.

    Attributes
    ----------
    passages : list[dict]
        Parallel list to the BM25 corpus.  Each dict must contain at
        minimum: id, text, reference, act_code, source_url,
        verification_status, heading.
    """

    def __init__(self, tokeniser: str = "en"):
        self._bm25  = None
        self.passages: List[Dict] = []
        self.tokeniser = tokeniser if tokeniser in _TOKENISERS else "en"

    def _tok(self, text: str) -> List[str]:
        return _TOKENISERS[self.tokeniser](text)

    def build(self, passages: List[Dict]) -> None:
        """
        Build the index from a list of passage dicts.

        Parameters
        ----------
        passages : list[dict]
            Each entry must have a 'text' key with the string to index.
        """
        if not _available():
            logger.warning(
                "rank-bm25 not installed — BM25 unavailable. "
                "Run: pip install rank-bm25==0.2.2"
            )
            return

        if not passages:
            logger.warning("BM25Index.build() called with empty passage list.")
            return

        from rank_bm25 import BM25Okapi

        self.passages = passages
        corpus = [self._tok(p["text"]) for p in passages]
        self._bm25 = BM25Okapi(corpus)
        logger.info("BM25 index built: %d passages.", len(passages))

    def query(
        self,
        query_text: str,
        top_k: int = 10,
        normalise: bool = True,
    ) -> List[Tuple[Dict, float]]:
        """
        Retrieve the top-k passages for a query.

        Returns
        -------
        list of (passage_dict, normalised_score) tuples, sorted
        descending by score.  Score is normalised to [0, 1].
        Returns [] if the index has not been built or rank-bm25 is absent.
        normalise=False returns the raw BM25 scores (used to normalise two
        indexes jointly).
        """
        if self._bm25 is None:
            return []

        tokens = self._tok(query_text)
        if not tokens:
            return []

        raw_scores = self._bm25.get_scores(tokens)
        if not normalise:
            raw = [(self.passages[i], float(raw_scores[i])) for i in range(len(self.passages))]
            raw.sort(key=lambda x: x[1], reverse=True)
            return raw[:top_k]

        # Normalise: divide by max score so scores are in [0, 1]
        max_score = float(raw_scores.max()) if raw_scores.max() > 0 else 1.0
        norm_scores = raw_scores / max_score

        # Pair with passage metadata and sort
        scored = [
            (self.passages[i], float(norm_scores[i]))
            for i in range(len(self.passages))
        ]
        scored.sort(key=lambda x: x[1], reverse=True)
        return scored[:top_k]

    def save(self, index_path: str) -> bool:
        """Persist the index to disk using pickle."""
        if self._bm25 is None:
            logger.warning("BM25Index.save(): index not built, nothing to save.")
            return False
        out = Path(index_path) / BM25_INDEX_FILE
        out.parent.mkdir(parents=True, exist_ok=True)
        with open(out, "wb") as f:
            pickle.dump({"bm25": self._bm25, "passages": self.passages,
                         "tokeniser": self.tokeniser}, f)
        logger.info("BM25 index saved to %s", out)
        return True

    @classmethod
    def load(cls, index_path: str) -> Optional["BM25Index"]:
        """Load a persisted BM25 index from disk."""
        path = Path(index_path) / BM25_INDEX_FILE
        if not path.exists():
            logger.info("No BM25 index found at %s", path)
            return None
        try:
            with open(path, "rb") as f:
                data = pickle.load(f)
            idx = cls(tokeniser=data.get("tokeniser", "en"))
            idx._bm25    = data["bm25"]
            idx.passages  = data["passages"]
            logger.info("BM25 index loaded: %d passages from %s", len(idx.passages), path)
            return idx
        except Exception as exc:
            logger.error("Failed to load BM25 index: %s", exc)
            return None

    @property
    def is_ready(self) -> bool:
        return self._bm25 is not None

    def __len__(self) -> int:
        return len(self.passages)


# ── Module-level singleton ─────────────────────────────────────────────

_bm25_cache: Optional[BM25Index] = None


def get_bm25_index(passages: Optional[List[Dict]] = None) -> BM25Index:
    """
    Return the module-level BM25Index singleton.

    If `passages` is provided, rebuild the index (used when new sections
    are loaded into the DB).  Otherwise return the cached instance.
    """
    global _bm25_cache

    if passages is not None:
        _bm25_cache = BM25Index()
        _bm25_cache.build(passages)
        return _bm25_cache

    if _bm25_cache is None:
        # Try loading from disk
        try:
            from django.conf import settings
            idx_path = getattr(settings, "FAISS_INDEX_PATH", "")
            if idx_path:
                loaded = BM25Index.load(idx_path)
                if loaded:
                    _bm25_cache = loaded
                    return _bm25_cache
        except Exception:
            pass
        # Empty index — will return empty results
        _bm25_cache = BM25Index()

    return _bm25_cache


def reset_bm25_cache():
    """Clear the singleton (used in tests)."""
    global _bm25_cache
    _bm25_cache = None
