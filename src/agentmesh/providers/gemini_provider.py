"""
Google Gemini provider adapter.

Uses the OpenAI-compatible endpoint via google-generativeai SDK
or falls back to direct OpenAI-compatible HTTP API.

Default model: gemini-2.5-pro
API Base: https://generativelanguage.googleapis.com/v1beta/openai
"""

from __future__ import annotations

import logging

from . import OpenAICompatibleProvider

logger = logging.getLogger("agentmesh.providers.gemini")

DEFAULT_GEMINI_MODEL = "gemini-2.5-pro"
DEFAULT_GEMINI_API_BASE = "https://generativelanguage.googleapis.com/v1beta/openai"


class GeminiProvider(OpenAICompatibleProvider):
    """
    Google Gemini provider using OpenAI-compatible endpoint.

    Environment variables:
        GEMINI_API_KEY — Google AI Studio / Vertex AI API key
    """

    def __init__(
        self,
        api_key: str = "",
        api_base: str = "",
        default_model: str = "",
    ):
        super().__init__(
            name="gemini",
            api_base=api_base or DEFAULT_GEMINI_API_BASE,
            api_key=api_key,
            default_model=default_model or DEFAULT_GEMINI_MODEL,
        )

    def _build_headers(self):
        headers = {"Content-Type": "application/json"}
        if self.api_key:
            headers["Authorization"] = f"Bearer {self.api_key}"
        return headers
