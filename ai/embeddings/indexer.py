"""
ai.embeddings.indexer
──────────────────────
Build, save, and load a FAISS index from a list of text passages.

The index stores:
- float32 L2-normalised vectors (inner-product search = cosine similarity)
- A parallel list of passage metadata dicts (id, text snippet, source info)

Both are written to disk so the index survives server restarts without
re-encoding.

File layout (FAISS_INDEX_PATH in settings):
    <index_path>/
        legal_sections.index    — FAISS flat index (binary)
        legal_sections.meta.json — passage metadata list

FAISS is optional in Phase 2. When not installed, the indexer returns
graceful errors and the retrieval layer falls back to BM25-only mode.

Dependencies (install when ready)
----------------------------------
    pip install faiss-cpu==1.8.0        # CPU-only
    # OR
    pip install faiss-gpu               # for CUDA (use with RTX 4070)
"""

import json
import logging
import os
from pathlib import Path
from typing import Dict, List, Optional

import numpy as np

logger = logging.getLogger(__name__)

INDEX_FILE_NAME = "legal_sections.index"
META_FILE_NAME  = "legal_sections.meta.json"


def _faiss_available() -> bool:
    try:
        import faiss  # noqa: F401
        return True
    except ImportError:
        return False


def build_index(
    passages: List[Dict],
    encoder,
    index_path: str,
    batch_size: int = 64,
) -> bool:
    """
    Encode passages and build a FAISS flat index.

    Parameters
    ----------
    passages : list[dict]
        Each dict must have at least:
          { 'id': int, 'text': str, 'reference': str, 'act_code': str,
            'source_url': str, 'verification_status': str }
    encoder : EmbeddingEncoder
        Encoder to produce vectors.
    index_path : str
        Directory where the index files will be written.
    batch_size : int
        Encoding batch size.

    Returns
    -------
    bool  True on success, False if FAISS is unavailable or encoding fails.
    """
    if not _faiss_available():
        logger.warning(
            "FAISS is not installed — index not built. "
            "Install faiss-cpu and re-run build_legal_index."
        )
        return False

    import faiss

    if not passages:
        logger.warning("No passages provided to build_index.")
        return False

    texts = [p["text"] for p in passages]
    logger.info("Encoding %d passages for FAISS index ...", len(texts))

    try:
        vectors = encoder.encode(texts, batch_size=batch_size, show_progress=True)
    except Exception as exc:
        logger.error("Encoding failed: %s", exc)
        return False

    # L2-normalise so inner-product = cosine similarity
    norms = np.linalg.norm(vectors, axis=1, keepdims=True)
    norms = np.where(norms == 0, 1.0, norms)
    vectors = (vectors / norms).astype(np.float32)

    dim = vectors.shape[1]
    index = faiss.IndexFlatIP(dim)  # inner product on normalised vectors = cosine
    index.add(vectors)

    out_dir = Path(index_path)
    out_dir.mkdir(parents=True, exist_ok=True)

    index_file = str(out_dir / INDEX_FILE_NAME)
    meta_file  = str(out_dir / META_FILE_NAME)

    faiss.write_index(index, index_file)
    with open(meta_file, "w", encoding="utf-8") as f:
        json.dump(passages, f, ensure_ascii=False, indent=2)

    logger.info(
        "FAISS index built: %d vectors, dim=%d  → %s",
        index.ntotal, dim, index_file,
    )
    return True


def load_index(index_path: str):
    """
    Load a previously built FAISS index and its metadata.

    Returns
    -------
    (faiss.Index, list[dict]) or (None, []) if unavailable.
    """
    if not _faiss_available():
        logger.warning("FAISS not installed — cannot load index.")
        return None, []

    import faiss

    out_dir    = Path(index_path)
    index_file = out_dir / INDEX_FILE_NAME
    meta_file  = out_dir / META_FILE_NAME

    if not index_file.exists() or not meta_file.exists():
        logger.info("FAISS index files not found at %s — run build_legal_index.", index_path)
        return None, []

    try:
        index = faiss.read_index(str(index_file))
        with open(meta_file, "r", encoding="utf-8") as f:
            passages = json.load(f)
        logger.info("FAISS index loaded: %d vectors from %s", index.ntotal, index_file)
        return index, passages
    except Exception as exc:
        logger.error("Failed to load FAISS index: %s", exc)
        return None, []


def index_exists(index_path: str) -> bool:
    """Return True if both FAISS index files exist on disk."""
    out_dir = Path(index_path)
    return (out_dir / INDEX_FILE_NAME).exists() and (out_dir / META_FILE_NAME).exists()
