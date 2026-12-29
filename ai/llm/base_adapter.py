"""
ai.llm.base_adapter
────────────────────
Abstract base class for all LLM adapters.

Every adapter must implement `generate()` and `generate_structured()`.
The structured variant is the primary interface for BNS-JDSS — it always
returns a dict that can be validated against the Pydantic schemas in
ai.prompts.structured_output.

Adapter implementations
-----------------------
MockAdapter       — deterministic, no model required (default in tests)
APIAdapter        — OpenAI-compatible REST API
LocalGGUFAdapter  — llama-cpp-python local inference (Phase 5+)

Selection is controlled by LLM_BACKEND in Django settings:
  "mock"        → MockAdapter
  "api"         → APIAdapter
  "local_gguf"  → LocalGGUFAdapter

The adapter is instantiated once at module level via get_adapter().
"""

import logging
from abc import ABC, abstractmethod
from typing import Any, Dict, List, Optional

logger = logging.getLogger(__name__)

# Standard message format (OpenAI-compatible)
Message = Dict[str, str]  # {"role": "system"|"user"|"assistant", "content": str}


class LLMAdapter(ABC):
    """
    Abstract base.  All adapters must implement these two methods.
    """

    @property
    @abstractmethod
    def name(self) -> str:
        """Human-readable adapter name, e.g. 'mock', 'openai-gpt-4o-mini'."""

    @property
    @abstractmethod
    def model_id(self) -> str:
        """Specific model identifier used by this adapter."""

    @abstractmethod
    def generate(
        self,
        messages: List[Message],
        max_tokens: int = 2048,
        temperature: float = 0.1,
        **kwargs: Any,
    ) -> str:
        """
        Generate a text response from a list of messages.

        Parameters
        ----------
        messages : list[dict]
            OpenAI-compatible message list.
        max_tokens : int
            Maximum tokens in the response.
        temperature : float
            Sampling temperature (lower = more deterministic).

        Returns
        -------
        str  Raw text response from the model.
        """

    @abstractmethod
    def generate_structured(
        self,
        messages: List[Message],
        max_tokens: int = 2048,
        temperature: float = 0.1,
        **kwargs: Any,
    ) -> Dict[str, Any]:
        """
        Generate a structured (JSON-parseable) response.

        Returns
        -------
        dict  Parsed JSON from the model response.
              Returns {} on parse failure — never raises.
        """

    def is_available(self) -> bool:
        """Return True if this adapter can accept requests right now."""
        return True


# ── Factory ───────────────────────────────────────────────────────────

_adapter_cache: Optional[LLMAdapter] = None


def get_adapter(force_mock: bool = False) -> LLMAdapter:
    """
    Return the configured LLM adapter, using a module-level cache.

    Falls back to MockAdapter when:
    - force_mock=True
    - LLM_BACKEND setting is "mock" or missing
    - The configured backend raises an ImportError
    """
    global _adapter_cache

    if force_mock:
        from ai.llm.mock_adapter import MockAdapter
        return MockAdapter()

    if _adapter_cache is not None:
        return _adapter_cache

    try:
        from django.conf import settings
        backend = getattr(settings, "LLM_BACKEND", "mock").lower()
    except Exception:
        backend = "mock"

    if backend == "mock":
        from ai.llm.mock_adapter import MockAdapter
        _adapter_cache = MockAdapter()

    elif backend == "api":
        from ai.llm.api_adapter import APIAdapter
        try:
            _adapter_cache = APIAdapter()
        except Exception as exc:
            logger.warning("APIAdapter init failed (%s) — falling back to MockAdapter.", exc)
            from ai.llm.mock_adapter import MockAdapter
            _adapter_cache = MockAdapter()

    elif backend == "local_gguf":
        try:
            from ai.llm.local_adapter import LocalGGUFAdapter
            _adapter_cache = LocalGGUFAdapter()
        except Exception as exc:
            logger.warning("LocalGGUFAdapter init failed (%s) — falling back to MockAdapter.", exc)
            from ai.llm.mock_adapter import MockAdapter
            _adapter_cache = MockAdapter()

    else:
        logger.warning("Unknown LLM_BACKEND '%s' — using MockAdapter.", backend)
        from ai.llm.mock_adapter import MockAdapter
        _adapter_cache = MockAdapter()

    logger.info("LLM adapter: %s (%s)", _adapter_cache.name, _adapter_cache.model_id)
    return _adapter_cache


def reset_adapter_cache():
    """Clear cached adapter instance (used in tests)."""
    global _adapter_cache
    _adapter_cache = None
