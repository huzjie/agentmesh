"""
Custom provider adapter — accepts arbitrary base_url and api_key.

Use this for any OpenAI-compatible endpoint not covered by the
built-in provider list (e.g., self-hosted vLLM, LiteLLM proxy,
third-party gateways).

Default model: gpt-3.5-turbo (generic fallback)
"""

from __future__ import annotations

import logging

from . import OpenAICompatibleProvider

logger = logging.getLogger("agentmesh.providers.custom")

DEFAULT_CUSTOM_MODEL = "gpt-3.5-turbo"


class CustomProvider(OpenAICompatibleProvider):
    """
    Custom OpenAI-compatible provider with user-supplied base URL and API key.

    Usage:
        provider = CustomProvider(
            api_base="https://my-gateway.example.com/v1",
            api_key="sk-...",
            default_model="my-fine-tuned-model",
        )
        response = await provider.chat([{"role": "user", "content": "Hello"}])
    """

    def __init__(
        self,
        api_key: str = "",
        api_base: str = "",
        default_model: str = "",
        name: str = "custom",
    ):
        if not api_base:
            raise ValueError(
                "CustomProvider requires an api_base. "
                "Provide the base URL of your OpenAI-compatible endpoint."
            )
        super().__init__(
            name=name,
            api_base=api_base,
            api_key=api_key,
            default_model=default_model or DEFAULT_CUSTOM_MODEL,
        )
