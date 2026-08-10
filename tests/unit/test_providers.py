"""
Unit tests for :mod:`agentmesh.providers`.

These tests never hit a real LLM endpoint. They cover the registry wiring
(built-ins, error paths) and the off-line :class:`MockProvider` already defined
in ``tests/conftest.py``.
"""
from __future__ import annotations

import pytest

from agentmesh.core.exceptions import ProviderError
from agentmesh.providers import BaseProvider, LLMResponse, ProviderRegistry

# Providers that are *only* registered when an API key is configured.
KEYED_PROVIDERS = [
    "openai",
    "anthropic",
    "deepseek",
    "gemini",
    "qwen",
    "zhipu",
    "kimi",
    "minimax",
]
# Providers that are always present (local/offline models).
ALWAYS_PRESENT = ["ollama", "local"]
EXPECTED_BUILTINS = sorted(KEYED_PROVIDERS + ALWAYS_PRESENT)


def _enable_all_keys(cfg) -> None:
    for name in KEYED_PROVIDERS:
        getattr(cfg.providers, name).api_key = "test-key"


@pytest.mark.asyncio
async def test_initialize_with_all_keys_registers_every_builtin(config_factory):
    """When every keyed provider has a key, all 10 built-ins appear."""
    config_factory(_enable_all_keys)
    registry = ProviderRegistry()
    await registry.initialize()

    assert sorted(registry.available_providers) == EXPECTED_BUILTINS


@pytest.mark.asyncio
async def test_local_and_ollama_always_registered(config_factory):
    """Offline providers are registered even with an empty config."""
    config_factory()  # no keys
    registry = ProviderRegistry()
    await registry.initialize()

    providers = registry.available_providers
    assert "ollama" in providers
    assert "local" in providers
    # No keyed provider should be present.
    for name in KEYED_PROVIDERS:
        assert name not in providers


@pytest.mark.asyncio
async def test_get_unknown_provider_raises(config_factory):
    """Looking up a provider that was never registered raises ProviderError."""
    config_factory()
    registry = ProviderRegistry()
    await registry.initialize()

    with pytest.raises(ProviderError):
        registry.get("does-not-exist")


@pytest.mark.asyncio
async def test_chat_to_unknown_provider_raises(config_factory):
    """The registry's chat helper forwards the same 'not found' error."""
    config_factory()
    registry = ProviderRegistry()
    await registry.initialize()

    with pytest.raises(ProviderError):
        await registry.chat("nope", messages=[{"role": "user", "content": "hi"}])


@pytest.mark.asyncio
async def test_register_custom_provider_and_chat(config_factory, mock_provider):
    """A registered custom provider is reachable via ``chat`` and records the call."""
    config_factory()
    registry = ProviderRegistry()
    await registry.initialize()

    registry.register("mock", mock_provider)
    assert "mock" in registry.available_providers

    response = await registry.chat(
        "mock",
        messages=[{"role": "user", "content": "hello"}],
        model="mock-model-1",
    )

    assert isinstance(response, LLMResponse)
    assert response.content == "canned completion"
    assert response.provider == "mock"
    assert response.model == "mock-model-1"
    # The registry forwarded the call through to the provider implementation.
    assert len(mock_provider.calls) == 1
    recorded = mock_provider.calls[0]
    assert recorded["messages"] == [{"role": "user", "content": "hello"}]
    assert recorded["model"] == "mock-model-1"


@pytest.mark.asyncio
async def test_registered_provider_chat_stream(config_factory, mock_provider):
    """Streaming delegates to the provider's ``chat_stream`` implementation."""
    config_factory()
    registry = ProviderRegistry()
    await registry.initialize()
    registry.register("mock", mock_provider)

    chunks = [chunk async for chunk in registry.chat_stream("mock", messages=[{"role": "user", "content": "x"}])]
    assert "".join(chunks).strip() == "canned completion"
    assert mock_provider.calls[-1]["stream"] is True


@pytest.mark.asyncio
async def test_provider_error_propagates_through_registry(config_factory):
    """
    A provider that raises (e.g. because it was rate-limited by the upstream
    API) surfaces the failure to the caller instead of being swallowed.

    This is the realistic "rate-limit path": the registry does not implement
    throttling itself, so it must propagate the provider's error so that
    higher layers can retry / back off.
    """
    config_factory()

    class RateLimitedProvider(BaseProvider):
        def __init__(self):
            super().__init__(name="rl", api_base="http://x", api_key="k")

        async def chat(self, messages, model="", **kwargs):
            raise ProviderError("rate limited", provider=self.name)

        async def chat_stream(self, messages, model="", **kwargs):
            raise ProviderError("rate limited", provider=self.name)

    registry = ProviderRegistry()
    await registry.initialize()
    registry.register("rl", RateLimitedProvider())

    with pytest.raises(ProviderError) as exc_info:
        await registry.chat("rl", messages=[{"role": "user", "content": "hi"}])
    assert "rate limited" in str(exc_info.value)


@pytest.mark.asyncio
async def test_default_provider_is_openai_when_keyed(config_factory):
    """Sanity check that the openai provider resolves once its key is set."""
    config_factory(_enable_all_keys)
    registry = ProviderRegistry()
    await registry.initialize()
    assert registry.get("openai").name == "openai"
