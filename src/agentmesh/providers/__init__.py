"""
AgentMesh LLM Providers — Multi-provider AI model integration.

Supports 10+ providers with a unified interface:
- OpenAI (GPT-5.6 series)
- Anthropic (Claude series)
- DeepSeek (V4 series)
- Google (Gemini series)
- Alibaba (Qwen series)
- Zhipu (GLM series)
- Moonshot (Kimi series)
- MiniMax
- Ollama (local models)
- Custom OpenAI-compatible endpoints
"""

from __future__ import annotations

from abc import ABC, abstractmethod
from typing import Any, AsyncIterator, Dict, List, Optional

import httpx
import structlog

from agentmesh.core.config import get_config
from agentmesh.core.exceptions import ProviderError

logger = structlog.get_logger("agentmesh.providers")


class LLMResponse:
    """Unified LLM response across all providers."""

    def __init__(
        self,
        content: str,
        model: str = "",
        provider: str = "",
        usage: Optional[Dict[str, int]] = None,
        finish_reason: str = "stop",
        raw: Optional[Dict[str, Any]] = None,
    ):
        self.content = content
        self.model = model
        self.provider = provider
        self.usage = usage or {}
        self.finish_reason = finish_reason
        self.raw = raw or {}

    def __repr__(self) -> str:
        return f"LLMResponse(provider={self.provider}, model={self.model}, content_len={len(self.content)})"


class BaseProvider(ABC):
    """Abstract base class for LLM providers."""

    def __init__(self, name: str, api_base: str, api_key: str = "", default_model: str = ""):
        self.name = name
        self.api_base = api_base.rstrip("/")
        self.api_key = api_key
        self.default_model = default_model
        self._client: Optional[httpx.AsyncClient] = None

    @property
    def client(self) -> httpx.AsyncClient:
        if self._client is None:
            self._client = httpx.AsyncClient(
                base_url=self.api_base,
                timeout=httpx.Timeout(120.0),
                headers=self._build_headers(),
            )
        return self._client

    def _build_headers(self) -> Dict[str, str]:
        return {
            "Content-Type": "application/json",
            "Authorization": f"Bearer {self.api_key}",
        }

    @abstractmethod
    async def chat(
        self,
        messages: List[Dict[str, str]],
        model: str = "",
        temperature: float = 0.7,
        max_tokens: int = 4096,
        tools: Optional[List[Dict]] = None,
        **kwargs: Any,
    ) -> LLMResponse:
        """Send a chat completion request."""
        ...

    @abstractmethod
    async def chat_stream(
        self,
        messages: List[Dict[str, str]],
        model: str = "",
        temperature: float = 0.7,
        max_tokens: int = 4096,
        **kwargs: Any,
    ) -> AsyncIterator[str]:
        """Stream chat completion tokens."""
        ...

    async def close(self) -> None:
        """Close the HTTP client."""
        if self._client:
            await self._client.aclose()
            self._client = None


class OpenAICompatibleProvider(BaseProvider):
    """
    Provider for OpenAI and OpenAI-compatible APIs.
    Works with: OpenAI, DeepSeek, Ollama, vLLM, and any OpenAI-compatible endpoint.
    """

    def _build_headers(self) -> Dict[str, str]:
        headers = {"Content-Type": "application/json"}
        if self.api_key and self.api_key != "not-needed":
            headers["Authorization"] = f"Bearer {self.api_key}"
        return headers

    async def chat(
        self,
        messages: List[Dict[str, str]],
        model: str = "",
        temperature: float = 0.7,
        max_tokens: int = 4096,
        tools: Optional[List[Dict]] = None,
        **kwargs: Any,
    ) -> LLMResponse:
        model = model or self.default_model
        payload = {
            "model": model,
            "messages": messages,
            "temperature": temperature,
            "max_tokens": max_tokens,
        }
        if tools:
            payload["tools"] = tools
            payload["tool_choice"] = "auto"

        try:
            response = await self.client.post("/chat/completions", json=payload)
            response.raise_for_status()
            data = response.json()

            choice = data["choices"][0]
            content = choice["message"].get("content", "") or ""

            # Handle tool calls
            if "tool_calls" in choice["message"]:
                tool_calls = choice["message"]["tool_calls"]
                content = f"[Tool Calls: {len(tool_calls)}] " + content

            return LLMResponse(
                content=content,
                model=data.get("model", model),
                provider=self.name,
                usage=data.get("usage"),
                finish_reason=choice.get("finish_reason", "stop"),
                raw=data,
            )
        except httpx.HTTPStatusError as e:
            raise ProviderError(f"{self.name} API error: {e.response.status_code} - {e.response.text}", provider=self.name)
        except Exception as e:
            raise ProviderError(f"{self.name} request failed: {e}", provider=self.name)

    async def chat_stream(
        self,
        messages: List[Dict[str, str]],
        model: str = "",
        temperature: float = 0.7,
        max_tokens: int = 4096,
        **kwargs: Any,
    ) -> AsyncIterator[str]:
        model = model or self.default_model
        payload = {
            "model": model,
            "messages": messages,
            "temperature": temperature,
            "max_tokens": max_tokens,
            "stream": True,
        }

        try:
            async with self.client.stream("POST", "/chat/completions", json=payload) as response:
                response.raise_for_status()
                async for line in response.aiter_lines():
                    if line.startswith("data: "):
                        data_str = line[6:]
                        if data_str == "[DONE]":
                            break
                        try:
                            import json
                            chunk = json.loads(data_str)
                            delta = chunk.get("choices", [{}])[0].get("delta", {})
                            content = delta.get("content", "")
                            if content:
                                yield content
                        except json.JSONDecodeError:
                            continue
        except httpx.HTTPStatusError as e:
            raise ProviderError(f"{self.name} streaming error: {e.response.status_code}", provider=self.name)


class AnthropicProvider(BaseProvider):
    """Provider for Anthropic Claude models."""

    def _build_headers(self) -> Dict[str, str]:
        return {
            "Content-Type": "application/json",
            "x-api-key": self.api_key,
            "anthropic-version": "2023-06-01",
        }

    async def chat(
        self,
        messages: List[Dict[str, str]],
        model: str = "",
        temperature: float = 0.7,
        max_tokens: int = 4096,
        tools: Optional[List[Dict]] = None,
        **kwargs: Any,
    ) -> LLMResponse:
        model = model or self.default_model

        # Convert messages to Anthropic format
        system_msg = ""
        anthropic_messages = []
        for msg in messages:
            if msg["role"] == "system":
                system_msg = msg["content"]
            else:
                anthropic_messages.append({"role": msg["role"], "content": msg["content"]})

        payload = {
            "model": model,
            "messages": anthropic_messages,
            "max_tokens": max_tokens,
            "temperature": temperature,
        }
        if system_msg:
            payload["system"] = system_msg
        if tools:
            payload["tools"] = tools

        try:
            response = await self.client.post("/messages", json=payload)
            response.raise_for_status()
            data = response.json()

            content_blocks = data.get("content", [])
            text_content = ""
            for block in content_blocks:
                if block.get("type") == "text":
                    text_content += block.get("text", "")

            return LLMResponse(
                content=text_content,
                model=data.get("model", model),
                provider=self.name,
                usage={
                    "input_tokens": data.get("usage", {}).get("input_tokens", 0),
                    "output_tokens": data.get("usage", {}).get("output_tokens", 0),
                },
                finish_reason=data.get("stop_reason", "stop"),
                raw=data,
            )
        except httpx.HTTPStatusError as e:
            raise ProviderError(f"Anthropic API error: {e.response.status_code}", provider=self.name)
        except Exception as e:
            raise ProviderError(f"Anthropic request failed: {e}", provider=self.name)

    async def chat_stream(
        self,
        messages: List[Dict[str, str]],
        model: str = "",
        temperature: float = 0.7,
        max_tokens: int = 4096,
        **kwargs: Any,
    ) -> AsyncIterator[str]:
        # Anthropic streaming would require SSE parsing
        # For now, fall back to non-streaming
        response = await self.chat(messages, model, temperature, max_tokens, **kwargs)
        yield response.content


class ProviderRegistry:
    """
    Registry for all configured LLM providers.

    Usage:
        registry = ProviderRegistry()
        await registry.initialize()
        response = await registry.chat("openai", messages=[...])
    """

    def __init__(self):
        self._providers: Dict[str, BaseProvider] = {}
        self._default_provider = "openai"

    async def initialize(self, config_override: Optional[Dict] = None) -> None:
        """Initialize all configured providers."""
        config = get_config()
        providers_config = config.providers

        # OpenAI
        if providers_config.openai.api_key:
            self._providers["openai"] = OpenAICompatibleProvider(
                name="openai",
                api_base=providers_config.openai.api_base or "https://api.openai.com/v1",
                api_key=providers_config.openai.api_key,
                default_model=providers_config.openai.default_model or "gpt-5.6-luna",
            )

        # Anthropic
        if providers_config.anthropic.api_key:
            self._providers["anthropic"] = AnthropicProvider(
                name="anthropic",
                api_base=providers_config.anthropic.api_base or "https://api.anthropic.com",
                api_key=providers_config.anthropic.api_key,
                default_model=providers_config.anthropic.default_model or "claude-sonnet-5",
            )

        # DeepSeek
        if providers_config.deepseek.api_key:
            self._providers["deepseek"] = OpenAICompatibleProvider(
                name="deepseek",
                api_base=providers_config.deepseek.api_base or "https://api.deepseek.com/v1",
                api_key=providers_config.deepseek.api_key,
                default_model=providers_config.deepseek.default_model or "deepseek-v4-flash",
            )

        # Google Gemini
        from agentmesh.providers.gemini_provider import GeminiProvider
        if providers_config.gemini.api_key:
            self._providers["gemini"] = GeminiProvider(
                api_key=providers_config.gemini.api_key,
                api_base=providers_config.gemini.api_base or "",
                default_model=providers_config.gemini.default_model or "",
            )

        # Alibaba Qwen
        from agentmesh.providers.qwen_provider import QwenProvider
        if providers_config.qwen.api_key:
            self._providers["qwen"] = QwenProvider(
                api_key=providers_config.qwen.api_key,
                api_base=providers_config.qwen.api_base or "",
                default_model=providers_config.qwen.default_model or "",
            )

        # Zhipu GLM
        from agentmesh.providers.zhipu_provider import ZhipuProvider
        if providers_config.zhipu.api_key:
            self._providers["zhipu"] = ZhipuProvider(
                api_key=providers_config.zhipu.api_key,
                api_base=providers_config.zhipu.api_base or "",
                default_model=providers_config.zhipu.default_model or "",
            )

        # Moonshot Kimi
        from agentmesh.providers.kimi_provider import KimiProvider
        if providers_config.kimi.api_key:
            self._providers["kimi"] = KimiProvider(
                api_key=providers_config.kimi.api_key,
                api_base=providers_config.kimi.api_base or "",
                default_model=providers_config.kimi.default_model or "",
            )

        # MiniMax
        from agentmesh.providers.minimax_provider import MinimaxProvider
        if providers_config.minimax.api_key:
            self._providers["minimax"] = MinimaxProvider(
                api_key=providers_config.minimax.api_key,
                api_base=providers_config.minimax.api_base or "",
                default_model=providers_config.minimax.default_model or "",
            )

        # Ollama (local models)
        from agentmesh.providers.ollama_provider import OllamaProvider
        self._providers["ollama"] = OllamaProvider(
            api_base=providers_config.ollama.api_base or "",
            default_model=providers_config.ollama.default_model or "",
        )

        # Local (legacy alias for Ollama)
        self._providers["local"] = OpenAICompatibleProvider(
            name="local",
            api_base=providers_config.local.api_base or "http://localhost:11434/v1",
            api_key="not-needed",
            default_model=providers_config.local.default_model or "qwen3.7-plus",
        )

        logger.info("providers_initialized", count=len(self._providers), providers=list(self._providers.keys()))

    def get(self, name: str) -> BaseProvider:
        """Get a provider by name."""
        provider = self._providers.get(name)
        if provider is None:
            raise ProviderError(f"Provider '{name}' not found. Available: {list(self._providers.keys())}")
        return provider

    def register(self, name: str, provider: BaseProvider) -> None:
        """Register a custom provider."""
        self._providers[name] = provider
        logger.info("provider_registered", name=name)

    async def chat(
        self,
        provider: str,
        messages: List[Dict[str, str]],
        model: str = "",
        **kwargs: Any,
    ) -> LLMResponse:
        """Send a chat request to a specific provider."""
        return await self.get(provider).chat(messages, model=model, **kwargs)

    async def chat_stream(
        self,
        provider: str,
        messages: List[Dict[str, str]],
        model: str = "",
        **kwargs: Any,
    ) -> AsyncIterator[str]:
        """Stream chat tokens from a specific provider."""
        async for token in self.get(provider).chat_stream(messages, model=model, **kwargs):
            yield token

    async def close_all(self) -> None:
        """Close all provider connections."""
        for provider in self._providers.values():
            await provider.close()

    @property
    def available_providers(self) -> List[str]:
        return list(self._providers.keys())
