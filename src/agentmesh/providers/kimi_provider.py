"""
Moonshot Kimi provider adapter (OpenAI-compatible).

Default model: moonshot-v1-auto
API Base: https://api.moonshot.cn/v1
"""

from __future__ import annotations

import logging

from . import OpenAICompatibleProvider

logger = logging.getLogger("agentmesh.providers.kimi")

DEFAULT_KIMI_MODEL = "moonshot-v1-auto"
DEFAULT_KIMI_API_BASE = "https://api.moonshot.cn/v1"


class KimiProvider(OpenAICompatibleProvider):
    """
    Moonshot AI (Kimi) provider via OpenAI-compatible API.

    Environment variables:
        MOONSHOT_API_KEY — Moonshot API key
    """

    def __init__(
        self,
        api_key: str = "",
        api_base: str = "",
        default_model: str = "",
    ):
        super().__init__(
            name="kimi",
            api_base=api_base or DEFAULT_KIMI_API_BASE,
            api_key=api_key,
            default_model=default_model or DEFAULT_KIMI_MODEL,
        )
