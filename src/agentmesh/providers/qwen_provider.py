"""
Alibaba Qwen provider adapter (OpenAI-compatible).

Default model: qwen-max-2025-07-14
API Base: https://dashscope-intl.aliyuncs.com/compatible-mode/v1
"""

from __future__ import annotations

import logging

from . import OpenAICompatibleProvider

logger = logging.getLogger("agentmesh.providers.qwen")

DEFAULT_QWEN_MODEL = "qwen-max-2025-07-14"
DEFAULT_QWEN_API_BASE = "https://dashscope-intl.aliyuncs.com/compatible-mode/v1"


class QwenProvider(OpenAICompatibleProvider):
    """
    Alibaba Qwen (Tongyi Qianwen) provider via OpenAI-compatible API.

    Environment variables:
        DASHSCOPE_API_KEY — Alibaba Cloud DashScope API key
    """

    def __init__(
        self,
        api_key: str = "",
        api_base: str = "",
        default_model: str = "",
    ):
        super().__init__(
            name="qwen",
            api_base=api_base or DEFAULT_QWEN_API_BASE,
            api_key=api_key,
            default_model=default_model or DEFAULT_QWEN_MODEL,
        )
