"""
MiniMax provider adapter (OpenAI-compatible).

Default model: abab6.5s-chat
API Base: https://api.minimax.chat/v1
"""

from __future__ import annotations

import logging

from . import OpenAICompatibleProvider

logger = logging.getLogger("agentmesh.providers.minimax")

DEFAULT_MINIMAX_MODEL = "abab6.5s-chat"
DEFAULT_MINIMAX_API_BASE = "https://api.minimax.chat/v1"


class MinimaxProvider(OpenAICompatibleProvider):
    """
    MiniMax provider via OpenAI-compatible API.

    Environment variables:
        MINIMAX_API_KEY — MiniMax API key
    """

    def __init__(
        self,
        api_key: str = "",
        api_base: str = "",
        default_model: str = "",
    ):
        super().__init__(
            name="minimax",
            api_base=api_base or DEFAULT_MINIMAX_API_BASE,
            api_key=api_key,
            default_model=default_model or DEFAULT_MINIMAX_MODEL,
        )
