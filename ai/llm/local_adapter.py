"""
ai.llm.local_adapter
─────────────────────
Local GGUF inference adapter using llama-cpp-python.

Hardware target: NVIDIA RTX 4070 Laptop GPU (8 GB VRAM)
Recommended model: Qwen3-4B Q4_K_M GGUF (~3 GB VRAM)

Setup (when ready — NOT auto-downloaded)
-----------------------------------------
1. pip install llama-cpp-python  (with CUDA support if using GPU)
   See: https://github.com/abetlen/llama-cpp-python
2. Download model GGUF file (e.g. from HuggingFace)
3. Set in .env:
     LLM_BACKEND    = local_gguf
     LLM_MODEL_PATH = /path/to/qwen3-4b.Q4_K_M.gguf
     LLM_CONTEXT_LENGTH = 4096

Notes
-----
- The model is lazy-loaded on the first generate() call.
- n_gpu_layers is set to -1 (all layers on GPU) by default; adjust for
  smaller VRAM.
- Responses are parsed for JSON exactly as in APIAdapter.
"""

import json
import logging
from typing import Any, Dict, List, Optional

from .base_adapter import LLMAdapter, Message

logger = logging.getLogger(__name__)


class LocalGGUFAdapter(LLMAdapter):

    def __init__(self):
        from django.conf import settings
        self._model_path = getattr(settings, "LLM_MODEL_PATH", "")
        self._ctx_len    = int(getattr(settings, "LLM_CONTEXT_LENGTH", 4096))
        self._llm: Optional[Any] = None

        if not self._model_path:
            raise ValueError(
                "LLM_MODEL_PATH is not configured. "
                "Set the path to your GGUF file in .env."
            )

    @property
    def name(self) -> str:
        return "local_gguf"

    @property
    def model_id(self) -> str:
        import os
        return os.path.basename(self._model_path)

    def _load(self):
        if self._llm is not None:
            return
        try:
            from llama_cpp import Llama
        except ImportError:
            raise RuntimeError(
                "llama-cpp-python is not installed. "
                "Run: pip install llama-cpp-python\n"
                "See docs/model_setup.md for GPU build instructions."
            )
        logger.info("Loading local GGUF model from %s ...", self._model_path)
        self._llm = Llama(
            model_path   = self._model_path,
            n_ctx        = self._ctx_len,
            n_gpu_layers = -1,   # all layers on GPU; set to 0 for CPU-only
            verbose      = False,
        )
        logger.info("Local GGUF model loaded.")

    def generate(
        self,
        messages: List[Message],
        max_tokens: int = 2048,
        temperature: float = 0.1,
        **kwargs: Any,
    ) -> str:
        self._load()
        response = self._llm.create_chat_completion(
            messages    = messages,
            max_tokens  = max_tokens,
            temperature = temperature,
        )
        return response["choices"][0]["message"]["content"]

    def generate_structured(
        self,
        messages: List[Message],
        max_tokens: int = 2048,
        temperature: float = 0.1,
        **kwargs: Any,
    ) -> Dict[str, Any]:
        from .json_utils import TRUNCATED_KEY, parse_json_lenient

        raw = self.generate(messages, max_tokens=max_tokens, temperature=temperature)
        data, truncated = parse_json_lenient(raw)
        if truncated:
            logger.warning("LocalGGUFAdapter: response was cut off; kept the complete part.")
            data[TRUNCATED_KEY] = True
        elif not data:
            logger.warning("LocalGGUFAdapter: could not parse JSON from model response.")
        return data
