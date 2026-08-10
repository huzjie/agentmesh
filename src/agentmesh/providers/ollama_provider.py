"""
Ollama local model provider adapter (OpenAI-compatible).

Default model: llama3.1
API Base: http://localhost:11434/v1
"""

from __future__ import annotations

import logging

from . import OpenAICompatibleProvider

logger = logging.getLogger("agentmesh.providers.ollama")

DEFAULT_OLLAMA_MODEL = "llama3.1"
DEFAULT_OLLAMA_API_BASE = "http://localhost:11434/v1"


class OllamaProvider(OpenAICompatibleProvider):
    """
    Ollama local model provider via OpenAI-compatible API.

    Supports any model pulled into the local Ollama instance.
    No API key required — set to "not-needed" internally.

    Usage:
        provider = OllamaProvider(default_model="qwen2.5:14b")
        response = await provider.chat([{"role": "user", "content": "Hello"}])
    """

    def __init__(
        self,
        api_key: str = "",
        api_base: str = "",
        default_model: str = "",
    ):
        super().__init__(
            name="ollama",
            api_base=api_base or DEFAULT_OLLAMA_API_BASE,
            api_key=api_key or "not-needed",
            default_model=default_model or DEFAULT_OLLAMA_MODEL,
        )
