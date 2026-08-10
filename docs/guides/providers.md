# LLM Providers Guide

AgentMesh supports 10+ LLM providers through a unified interface, enabling you to use the best model for each agent's task.

## Table of Contents

- [Supported Providers](#supported-providers)
- [Configuration](#configuration)
- [Provider Architecture](#provider-architecture)
- [Using Providers](#using-providers)
- [Provider-Specific Configuration](#provider-specific-configuration)
- [Custom Providers](#custom-providers)
- [Provider Registry API](#provider-registry-api)
- [Streaming Responses](#streaming-responses)
- [Error Handling](#error-handling)
- [Best Practices](#best-practices)

---

## Supported Providers

| Provider | Module | API Style | Default Model | Authentication |
|----------|--------|-----------|---------------|----------------|
| OpenAI | `OpenAICompatibleProvider` | OpenAI-compatible | `gpt-5.6-luna` | Bearer token |
| Anthropic | `AnthropicProvider` | Anthropic Messages | `claude-sonnet-5` | x-api-key |
| DeepSeek | `OpenAICompatibleProvider` | OpenAI-compatible | `deepseek-v4-flash` | Bearer token |
| Google Gemini | `GeminiProvider` | Gemini API | (from config) | API key |
| Alibaba Qwen | `QwenProvider` | OpenAI-compatible | (from config) | API key |
| Zhipu GLM | `ZhipuProvider` | OpenAI-compatible | (from config) | API key |
| Moonshot Kimi | `KimiProvider` | OpenAI-compatible | (from config) | API key |
| MiniMax | `MinimaxProvider` | MiniMax API | (from config) | API key |
| Ollama | `OllamaProvider` | OpenAI-compatible | (from config) | None (local) |
| Local | `OpenAICompatibleProvider` | OpenAI-compatible | `qwen3.7-plus` | Not needed |

---

## Configuration

### YAML Configuration (`config/default.yaml`)

```yaml
providers:
  openai:
    api_base: "https://api.openai.com/v1"
    api_key: "${OPENAI_API_KEY}"
    default_model: "gpt-5.6-luna"

  anthropic:
    api_base: "https://api.anthropic.com"
    api_key: "${ANTHROPIC_API_KEY}"
    default_model: "claude-sonnet-5"

  deepseek:
    api_base: "https://api.deepseek.com/v1"
    api_key: "${DEEPSEEK_API_KEY}"
    default_model: "deepseek-v4-flash"

  gemini:
    api_key: "${GEMINI_API_KEY}"
    default_model: "gemini-2.5-pro"

  qwen:
    api_base: "https://dashscope.aliyuncs.com/compatible-mode/v1"
    api_key: "${DASHSCOPE_API_KEY}"
    default_model: "qwen3.7-plus"

  zhipu:
    api_base: "https://open.bigmodel.cn/api/paas/v4"
    api_key: "${ZHIPU_API_KEY}"
    default_model: "glm-4.5-plus"

  kimi:
    api_base: "https://api.moonshot.cn/v1"
    api_key: "${MOONSHOT_API_KEY}"
    default_model: "kimi-k2"

  minimax:
    api_base: "https://api.minimax.chat/v1"
    api_key: "${MINIMAX_API_KEY}"
    default_model: "abab7-chat"

  ollama:
    api_base: "http://localhost:11434/v1"
    default_model: "llama3.3"

  local:
    api_base: "http://localhost:11434/v1"
    default_model: "qwen3.7-plus"

  custom:
    enabled: true
    allow_arbitrary_endpoints: false
```

### Environment Variables

```bash
# Required for each provider
export OPENAI_API_KEY="sk-..."
export ANTHROPIC_API_KEY="sk-ant-..."
export DEEPSEEK_API_KEY="sk-..."
export GEMINI_API_KEY="..."
export DASHSCOPE_API_KEY="sk-..."
export ZHIPU_API_KEY="..."
export MOONSHOT_API_KEY="sk-..."
export MINIMAX_API_KEY="..."
```

### Programmatic Configuration

```python
from agentmesh.core.config import load_config, set_config

# Load from file
config = load_config("config/production.yaml")

# Override at runtime
config.providers.openai.api_key = "sk-custom-key"
config.providers.openai.default_model = "gpt-5.6-luna"

set_config(config)
```

---

## Provider Architecture

### Base Class Hierarchy

```
BaseProvider (ABC)
├── OpenAICompatibleProvider   (OpenAI, DeepSeek, Ollama, Local)
├── AnthropicProvider          (Claude models)
├── GeminiProvider             (Google Gemini)
├── QwenProvider               (Alibaba Qwen)
├── ZhipuProvider              (Zhipu GLM)
├── KimiProvider               (Moonshot Kimi)
├── MinimaxProvider            (MiniMax)
└── OllamaProvider             (Local Ollama)
```

### Unified Response Format

All providers return `LLMResponse`:

```python
class LLMResponse:
    content: str              # Response text
    model: str                # Model used
    provider: str             # Provider name
    usage: Dict[str, int]     # Token usage
    finish_reason: str        # stop, length, tool_calls
    raw: Dict[str, Any]       # Raw provider response
```

---

## Using Providers

### Basic Chat Completion

```python
from agentmesh.providers import ProviderRegistry

registry = ProviderRegistry()
await registry.initialize()

response = await registry.chat(
    provider="openai",
    messages=[
        {"role": "system", "content": "You are a helpful assistant."},
        {"role": "user", "content": "Explain quantum computing in one paragraph."},
    ],
    model="gpt-5.6-luna",
    temperature=0.7,
    max_tokens=1024,
)

print(f"Response: {response.content}")
print(f"Model: {response.model}")
print(f"Tokens used: {response.usage}")
```

### With Tools/Function Calling

```python
tools = [
    {
        "type": "function",
        "function": {
            "name": "get_weather",
            "description": "Get current weather for a city",
            "parameters": {
                "type": "object",
                "properties": {
                    "city": {"type": "string", "description": "City name"},
                },
                "required": ["city"],
            },
        },
    }
]

response = await registry.get("openai").chat(
    messages=[{"role": "user", "content": "What's the weather in Tokyo?"}],
    tools=tools,
)
```

### Multiple Providers in One Workflow

```python
from agentmesh.core.models import AgentConfig, AgentRole

agents = [
    AgentConfig(
        name="openai-researcher",
        provider="openai",
        model="gpt-5.6-luna",
        role=AgentRole.WORKER,
    ),
    AgentConfig(
        name="claude-writer",
        provider="anthropic",
        model="claude-sonnet-5",
        role=AgentRole.WORKER,
    ),
    AgentConfig(
        name="deepseek-validator",
        provider="deepseek",
        model="deepseek-v4-flash",
        role=AgentRole.REVIEWER,
    ),
]
```

---

## Provider-Specific Configuration

### OpenAI

```yaml
providers:
  openai:
    api_base: "https://api.openai.com/v1"
    api_key: "${OPENAI_API_KEY}"
    default_model: "gpt-5.6-luna"
```

Supported models: `gpt-5.6-luna`, `gpt-5.6-solar`, `gpt-5.6-nebula`

### Anthropic Claude

```yaml
providers:
  anthropic:
    api_base: "https://api.anthropic.com"
    api_key: "${ANTHROPIC_API_KEY}"
    default_model: "claude-sonnet-5"
```

Supported models: `claude-sonnet-5`, `claude-opus-5`, `claude-haiku-5`

Note: Anthropic uses `x-api-key` header instead of `Bearer` token.

### DeepSeek

```yaml
providers:
  deepseek:
    api_base: "https://api.deepseek.com/v1"
    api_key: "${DEEPSEEK_API_KEY}"
    default_model: "deepseek-v4-flash"
```

Supported models: `deepseek-v4-flash`, `deepseek-v4-pro`, `deepseek-v4-lite`

### Google Gemini

```yaml
providers:
  gemini:
    api_key: "${GEMINI_API_KEY}"
    default_model: "gemini-2.5-pro"
```

### Local Models via Ollama

```yaml
providers:
  ollama:
    api_base: "http://localhost:11434/v1"
    default_model: "llama3.3"

  local:
    api_base: "http://localhost:11434/v1"
    default_model: "qwen3.7-plus"
```

Install and run Ollama:
```bash
# Install Ollama
curl -fsSL https://ollama.com/install.sh | sh

# Pull models
ollama pull llama3.3
ollama pull qwen3.7-plus

# Start server (usually auto-starts)
ollama serve
```

---

## Custom Providers

### Adding a Custom OpenAI-Compatible Endpoint

```python
from agentmesh.providers import OpenAICompatibleProvider, ProviderRegistry

registry = ProviderRegistry()
await registry.initialize()

# Register a custom provider
custom_provider = OpenAICompatibleProvider(
    name="my-custom-llm",
    api_base="https://my-llm-service.com/v1",
    api_key="my-api-key",
    default_model="my-model-v1",
)
registry.register("my-custom-llm", custom_provider)

# Use the custom provider
response = await registry.chat(
    provider="my-custom-llm",
    messages=[{"role": "user", "content": "Hello"}],
)
```

### Implementing a New Provider

```python
from agentmesh.providers import BaseProvider, LLMResponse
from typing import List, Dict, Optional, Any, AsyncIterator

class MyCustomProvider(BaseProvider):
    """Custom provider for a non-standard API."""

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

        # Build custom payload
        payload = {
            "prompt": self._format_messages(messages),
            "max_length": max_tokens,
            "temperature": temperature,
        }

        # Call your API
        response = await self.client.post("/generate", json=payload)
        response.raise_for_status()
        data = response.json()

        return LLMResponse(
            content=data["generated_text"],
            model=model,
            provider=self.name,
            usage={"total_tokens": data.get("token_count", 0)},
        )

    async def chat_stream(
        self,
        messages: List[Dict[str, str]],
        model: str = "",
        temperature: float = 0.7,
        max_tokens: int = 4096,
        **kwargs: Any,
    ) -> AsyncIterator[str]:
        response = await self.chat(messages, model, temperature, max_tokens, **kwargs)
        yield response.content

    def _format_messages(self, messages: List[Dict[str, str]]) -> str:
        return "\n".join(f"{m['role']}: {m['content']}" for m in messages)
```

---

## Provider Registry API

### List Available Providers

```python
# API
response = await client.get("/api/v1/providers")
print(response.json())
# {"providers": ["openai", "anthropic", "deepseek", ...], "total": 9}

# SDK
providers = registry.available_providers
```

### Direct Provider Chat via API

```python
response = await client.post("/api/v1/providers/openai/chat", json={
    "messages": [
        {"role": "user", "content": "Hello"}
    ],
    "model": "gpt-5.6-luna",
    "temperature": 0.7,
    "max_tokens": 1024,
})

result = response.json()
print(result["content"])
print(result["usage"])
```

### Provider Selection Logic

```python
def select_provider(task_type: str) -> str:
    """Select the best provider based on task requirements."""
    providers = {
        "code": "deepseek",       # DeepSeek excels at code
        "creative": "anthropic",  # Claude for creative writing
        "analysis": "openai",     # GPT for data analysis
        "reasoning": "deepseek",  # DeepSeek for complex reasoning
        "chat": "openai",         # GPT for conversational
        "local": "ollama",        # Ollama for offline/private
    }
    return providers.get(task_type, "openai")
```

---

## Streaming Responses

### Streaming Chat

```python
# Stream tokens as they arrive
async for token in registry.chat_stream(
    provider="openai",
    messages=[{"role": "user", "content": "Write a poem about AI"}],
    model="gpt-5.6-luna",
):
    print(token, end="", flush=True)
```

### Streaming via API Endpoint

Streaming is handled through the provider's native streaming protocol. For OpenAI-compatible providers, this uses Server-Sent Events (SSE).

---

## Error Handling

```python
from agentmesh.core.exceptions import ProviderError

try:
    response = await registry.chat(
        provider="openai",
        messages=[{"role": "user", "content": "Hello"}],
    )
except ProviderError as e:
    print(f"Provider error: {e.message}")
    print(f"Provider: {e.details.get('provider')}")
    print(f"Code: {e.code}")
except Exception as e:
    print(f"Unexpected error: {e}")
```

### Common Error Scenarios

| Error | Cause | Solution |
|-------|-------|----------|
| `ProviderError: Provider 'X' not found` | Unregistered provider | Register provider or check name spelling |
| `ProviderError: API error: 401` | Invalid API key | Check credentials |
| `ProviderError: API error: 429` | Rate limited | Implement backoff/retry |
| `ProviderError: API error: 503` | Service unavailable | Use fallback provider |
| `ProviderError: request failed` | Network issue | Check connectivity |

---

## Best Practices

1. **Configure API keys via environment variables**: Never hardcode API keys
2. **Set appropriate default models**: Each provider should have a sensible default model
3. **Use the right provider for the task**: Match provider strengths to task requirements
4. **Implement fallback providers**: Configure multiple providers for resilience
5. **Monitor token usage**: Track `response.usage` to manage costs
6. **Set reasonable timeouts**: The default is 120 seconds, adjust for long tasks
7. **Close connections properly**: Call `await provider.close()` or `registry.close_all()`
8. **Test with local models first**: Use Ollama for development to avoid API costs
9. **Handle rate limits gracefully**: Implement exponential backoff for 429 errors
10. **Use streaming for long responses**: Improves user experience for lengthy outputs
