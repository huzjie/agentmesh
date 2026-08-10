"""
Zhipu GLM provider adapter (OpenAI-compatible).

Default model: glm-4.5-flash
API Base: https://open.bigmodel.cn/api/paas/v4
"""

from __future__ import annotations

import logging

from . import OpenAICompatibleProvider

logger = logging.getLogger("agentmesh.providers.zhipu")

DEFAULT_ZHIPU_MODEL = "glm-4.5-flash"
DEFAULT_ZHIPU_API_BASE = "https://open.bigmodel.cn/api/paas/v4"


class ZhipuProvider(OpenAICompatibleProvider):
    """
    Zhipu AI (GLM / ChatGLM) provider via OpenAI-compatible API.

    Environment variables:
        ZHIPUAI_API_KEY — ZhipuAI API key
    """

    def __init__(
        self,
        api_key: str = "",
        api_base: str = "",
        default_model: str = "",
    ):
        super().__init__(
            name="zhipu",
            api_base=api_base or DEFAULT_ZHIPU_API_BASE,
            api_key=api_key,
            default_model=default_model or DEFAULT_ZHIPU_MODEL,
        )
