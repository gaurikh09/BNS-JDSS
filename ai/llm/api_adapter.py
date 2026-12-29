"""
ai.llm.api_adapter
───────────────────
OpenAI-compatible REST API adapter.

Supports any API that follows the /v1/chat/completions endpoint schema:
- OpenAI (GPT-4o, GPT-4o-mini, etc.)
- Azure OpenAI
- Ollama (http://localhost:11434/v1)
- LiteLLM proxy
- Groq, Together AI, Anyscale, etc.

Configuration (set in .env):
  LLM_BACKEND   = api
  LLM_API_URL   = https://api.openai.com/v1
  LLM_API_KEY   = sk-...
  LLM_MODEL_NAME = gpt-4o-mini

Security notes
--------------
- The API key is read from settings/env and never logged or returned.
- Request timeout is set to prevent hanging on slow providers.
- Response text is treated as untrusted input — JSON parsing errors are
  caught and returned as empty dicts, not raised.
"""

import json
import logging
from typing import Any, Dict, List

from .base_adapter import LLMAdapter, Message

logger = logging.getLogger(__name__)

DEFAULT_TIMEOUT  = 60   # seconds
MAX_JSON_RETRIES = 2    # retries to coerce malformed JSON


class APIAdapter(LLMAdapter):

    def __init__(self):
        from django.conf import settings

        self._api_url   = getattr(settings, "LLM_API_URL",   "").rstrip("/")
        self._api_key   = getattr(settings, "LLM_API_KEY",   "")
        self._model     = getattr(settings, "LLM_MODEL_NAME", "gpt-4o-mini")
        self._timeout   = int(getattr(settings, "LLM_TIMEOUT", DEFAULT_TIMEOUT))
        # Ask the server to constrain output to valid JSON in generate_structured
        # (OpenAI and Ollama support response_format={"type": "json_object"}).
        self._json_mode = bool(getattr(settings, "LLM_JSON_MODE", False))

        if not self._api_url:
            raise ValueError(
                "LLM_API_URL is not configured. "
                "Set it in .env before using LLM_BACKEND=api."
            )

    @property
    def name(self) -> str:
        return "api"

    @property
    def model_id(self) -> str:
        return self._model

    def generate(
        self,
        messages: List[Message],
        max_tokens: int = 2048,
        temperature: float = 0.1,
        json_mode: bool = False,
        **kwargs: Any,
    ) -> str:
        try:
            import httpx
        except ImportError:
            raise RuntimeError(
                "httpx is not installed. Run: pip install httpx"
            )

        payload = {
            "model":       self._model,
            "messages":    messages,
            "max_tokens":  max_tokens,
            "temperature": temperature,
        }
        if json_mode:
            payload["response_format"] = {"type": "json_object"}
        headers = {
            "Content-Type":  "application/json",
            "Authorization": f"Bearer {self._api_key}",
        }

        try:
            with httpx.Client(timeout=self._timeout) as client:
                resp = client.post(
                    f"{self._api_url}/chat/completions",
                    json=payload,
                    headers=headers,
                )
                resp.raise_for_status()
                data = resp.json()
                return data["choices"][0]["message"]["content"]
        except Exception as exc:
            logger.error("APIAdapter.generate failed: %s", exc)
            raise

    def generate_structured(
        self,
        messages: List[Message],
        max_tokens: int = 2048,
        temperature: float = 0.1,
        **kwargs: Any,
    ) -> Dict[str, Any]:
        from .json_utils import TRUNCATED_KEY, parse_json_lenient

        raw = self.generate(messages, max_tokens=max_tokens, temperature=temperature,
                            json_mode=self._json_mode)
        data, truncated = parse_json_lenient(raw)
        if truncated:
            # Usually the token limit: keep the complete items, flag the rest
            logger.warning("APIAdapter: response was cut off (max_tokens=%d); "
                           "kept the complete part.", max_tokens)
            data[TRUNCATED_KEY] = True
        elif not data:
            logger.warning("APIAdapter: could not parse JSON from model response.")
        return data

    def is_available(self) -> bool:
        return bool(self._api_url and self._api_key)
