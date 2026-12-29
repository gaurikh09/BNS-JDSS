"""
ai.embeddings.encoder
──────────────────────
Embedding encoder abstraction.

Architecture
------------
- `EmbeddingEncoder` is the abstract base class all encoders implement.
- `SentenceTransformerEncoder` wraps HuggingFace sentence-transformers.
- `MockEncoder` produces deterministic fixed-size vectors for tests;
  it never requires a model download.

The active encoder is selected by the `EMBEDDING_MODEL` setting:
  - Empty string / not set → MockEncoder (safe default, no GPU needed)
  - Any HuggingFace model ID or local path → SentenceTransformerEncoder

Usage
-----
    from ai.embeddings.encoder import get_encoder
    enc = get_encoder()                    # reads Django settings
    vectors = enc.encode(["text 1", ...])  # numpy float32 array

Model notes (Phase 2 setup, when ready)
-----------------------------------------
Recommended models for Indian legal text:
  BAAI/bge-m3                    — multilingual, 1024-dim, ~2 GB VRAM
  intfloat/multilingual-e5-large — multilingual, 1024-dim, ~2 GB VRAM

To enable:
  1. pip install sentence-transformers torch
  2. Set EMBEDDING_MODEL=BAAI/bge-m3 in .env
  3. Run the build_legal_index management command

These models are NOT downloaded automatically.
"""

import logging
from abc import ABC, abstractmethod
from typing import List, Optional

import numpy as np

logger = logging.getLogger(__name__)

# Embedding dimension used by MockEncoder and as default when model not loaded
MOCK_DIM = 128

# Max tokens per passage fed to a real embedding model (limits memory use)
MAX_SEQ_LENGTH = 512


def _gpu_fp16_enabled() -> bool:
    """GPU_FP16 setting (default False). Only consulted when running on a GPU."""
    try:
        from django.conf import settings
        return bool(getattr(settings, "GPU_FP16", False))
    except Exception:
        return False


class EmbeddingEncoder(ABC):
    """Abstract base — all encoders must implement encode()."""

    @property
    @abstractmethod
    def dimension(self) -> int:
        """Output vector dimension."""

    @abstractmethod
    def encode(
        self,
        texts: List[str],
        batch_size: int = 32,
        show_progress: bool = False,
    ) -> np.ndarray:
        """
        Encode a list of texts into float32 vectors.

        Parameters
        ----------
        texts : list[str]
            Input strings to encode.
        batch_size : int
            Number of strings per forward pass.
        show_progress : bool
            Print progress bar (useful for large corpora).

        Returns
        -------
        np.ndarray  shape (len(texts), dimension), dtype float32
        """


class MockEncoder(EmbeddingEncoder):
    """
    Deterministic encoder for tests and CI.
    Produces a fixed-size vector derived from the hash of the input text.
    Does NOT download any model.
    """

    def __init__(self, dim: int = MOCK_DIM):
        self._dim = dim

    @property
    def dimension(self) -> int:
        return self._dim

    def encode(
        self,
        texts: List[str],
        batch_size: int = 32,
        show_progress: bool = False,
    ) -> np.ndarray:
        import hashlib

        result = np.zeros((len(texts), self._dim), dtype=np.float32)
        for i, text in enumerate(texts):
            # Deterministic: same text always gives same vector
            seed = int(hashlib.md5(text.encode("utf-8")).hexdigest(), 16) % (2**32)
            rng = np.random.default_rng(seed)
            vec = rng.standard_normal(self._dim).astype(np.float32)
            norm = np.linalg.norm(vec)
            if norm > 0:
                vec = vec / norm
            result[i] = vec
        return result


class SentenceTransformerEncoder(EmbeddingEncoder):
    """
    Encoder backed by a sentence-transformers model.

    Lazy-loads the model on first call to encode() so that import of
    this module never triggers a download or GPU initialisation.

    Parameters
    ----------
    model_name_or_path : str
        HuggingFace model ID (e.g. 'BAAI/bge-m3') or local directory path.
    device : str, optional
        'cuda', 'cpu', or None (auto-detect).
    """

    def __init__(self, model_name_or_path: str, device: Optional[str] = None):
        self.model_name_or_path = model_name_or_path
        self.device = device
        self._model = None
        self._dim: Optional[int] = None

    def _load(self):
        if self._model is not None:
            return
        try:
            from sentence_transformers import SentenceTransformer
        except ImportError:
            raise RuntimeError(
                "sentence-transformers is not installed. "
                "Run: pip install sentence-transformers\n"
                "See docs/model_setup.md for hardware requirements."
            )
        logger.info("Loading embedding model: %s", self.model_name_or_path)
        import torch
        device = self.device
        if device is None:
            device = "cuda" if torch.cuda.is_available() else "cpu"
        model_kwargs = {}
        if str(device).startswith("cuda") and _gpu_fp16_enabled():
            # Half precision halves GPU and host memory; outputs are cast back
            # to float32 below.
            model_kwargs["dtype"] = torch.float16
        self._model = SentenceTransformer(
            self.model_name_or_path, device=device, model_kwargs=model_kwargs or None,
        )
        # BGE-M3 defaults to 8192 tokens; with large batches this needs 16+ GB
        # of RAM. Statutory passages fit well within 512 tokens.
        self._model.max_seq_length = MAX_SEQ_LENGTH
        self._dim = self._model.get_sentence_embedding_dimension()
        logger.info(
            "Embedding model loaded: %s  dim=%d  device=%s",
            self.model_name_or_path, self._dim, device,
        )

    @property
    def dimension(self) -> int:
        if self._dim is None:
            self._load()
        return self._dim

    def encode(
        self,
        texts: List[str],
        batch_size: int = 32,
        show_progress: bool = False,
    ) -> np.ndarray:
        self._load()
        vectors = self._model.encode(
            texts,
            batch_size=batch_size,
            show_progress_bar=show_progress,
            normalize_embeddings=True,
            convert_to_numpy=True,
        )
        return vectors.astype(np.float32)


# ── Factory ───────────────────────────────────────────────────────────

_encoder_cache: Optional[EmbeddingEncoder] = None


def get_encoder(force_mock: bool = False) -> EmbeddingEncoder:
    """
    Return the configured encoder, using a module-level cache.

    Falls back to MockEncoder when:
    - `force_mock=True`
    - EMBEDDING_MODEL setting is empty
    - sentence-transformers is not installed

    Parameters
    ----------
    force_mock : bool
        Always return MockEncoder (used in tests).
    """
    global _encoder_cache

    if force_mock:
        return MockEncoder()

    if _encoder_cache is not None:
        return _encoder_cache

    try:
        from django.conf import settings
        model_name = getattr(settings, "EMBEDDING_MODEL", "")
    except Exception:
        model_name = ""

    if not model_name:
        logger.info(
            "EMBEDDING_MODEL not configured — using MockEncoder. "
            "Set EMBEDDING_MODEL in .env to enable real embeddings."
        )
        _encoder_cache = MockEncoder()
        return _encoder_cache

    _encoder_cache = SentenceTransformerEncoder(model_name, device=_retrieval_device())
    return _encoder_cache


def _retrieval_device() -> Optional[str]:
    """
    RETRIEVAL_DEVICE setting: "" (auto: GPU if available), "cpu" or "cuda".
    Set "cpu" when a local LLM needs the whole GPU.
    """
    try:
        from django.conf import settings
        return (getattr(settings, "RETRIEVAL_DEVICE", "") or None)
    except Exception:
        return None


def reset_encoder_cache():
    """Clear the module-level cache (used in tests)."""
    global _encoder_cache
    _encoder_cache = None
