#!/usr/bin/env python3
"""
Custom tool example — define your own Tool and run it through the ToolRegistry.

AgentMesh ships a :class:`~agentmesh.tools.ToolRegistry` that maps a
:class:`~agentmesh.core.models.ToolDefinition` to an async *handler* function.
This example shows the idiomatic way to extend it:

1. Describe the tool with a :class:`ToolDefinition` (name, description, JSON
   schema for its parameters).
2. Implement an async ``handler(**params)``.
3. Bundle both in a small ``Tool`` helper and register it.
4. Execute it via ``registry.execute(name, params)`` — the exact call the API
   server makes when a client POSTs ``/api/v1/tools/{tool_name}/execute``.

Run it directly (no server required)::

    python examples/custom_tool.py
"""

from __future__ import annotations

import asyncio
import sys
from pathlib import Path
from typing import Any, Awaitable, Callable, Dict, List

# Make the local ``agentmesh`` package importable when run from the repo root.
_ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(_ROOT / "src"))

from agentmesh.core.models import ToolDefinition
from agentmesh.tools import ToolRegistry


class Tool:
    """
    A custom tool = a :class:`ToolDefinition` plus its async handler.

    Grouping them in one object keeps the contract (the schema the LLM sees)
    next to the implementation that fulfils it.
    """

    def __init__(
        self,
        name: str,
        description: str,
        handler: Callable[..., Awaitable[Any]],
        *,
        parameters: Dict[str, Any],
        required: List[str] | None = None,
        timeout: int = 60,
        max_retries: int = 1,
    ) -> None:
        self.definition = ToolDefinition(
            name=name,
            description=description,
            parameters=parameters,
            required_permissions=[],
            timeout=timeout,
            max_retries=max_retries,
        )
        if required is not None:
            self.definition.parameters.setdefault("required", required)
        self.handler = handler

    async def __call__(self, **params: Any) -> Any:
        return await self.handler(**params)


# --- the actual tool implementations -----------------------------------------


async def _word_count(text: str) -> Dict[str, int]:
    """Count words, characters and lines in a piece of text."""
    words = text.split()
    return {
        "words": len(words),
        "characters": len(text),
        "characters_no_spaces": len(text.replace(" ", "").replace("\n", "")),
        "lines": text.count("\n") + 1 if text else 0,
    }


async def _slugify(text: str, separator: str = "-") -> str:
    """Turn an arbitrary string into a URL-friendly slug."""
    cleaned = "".join(ch if ch.isalnum() or ch in " -_" else " " for ch in text.lower())
    while "  " in cleaned:
        cleaned = cleaned.replace("  ", " ")
    return cleaned.strip().replace(" ", separator)


async def _estimate_reading_time(text: str, words_per_minute: int = 200) -> Dict[str, Any]:
    """Estimate how long a human would need to read the text."""
    word_total = len(text.split())
    minutes = word_total / max(1, words_per_minute)
    return {
        "words": word_total,
        "words_per_minute": words_per_minute,
        "minutes": round(minutes, 2),
        "human": f"{minutes:.1f} min",
    }


def register_custom_tools(registry: ToolRegistry) -> List[str]:
    """Build the custom tools and register them. Returns the registered names."""
    tools = [
        Tool(
            "word_count",
            "Count words, characters and lines in a text",
            _word_count,
            parameters={
                "type": "object",
                "properties": {"text": {"type": "string", "description": "Text to analyse"}},
                "required": ["text"],
            },
        ),
        Tool(
            "slugify",
            "Convert a string into a URL-friendly slug",
            _slugify,
            parameters={
                "type": "object",
                "properties": {
                    "text": {"type": "string", "description": "Input string"},
                    "separator": {"type": "string", "description": "Word separator", "default": "-"},
                },
                "required": ["text"],
            },
        ),
        Tool(
            "estimate_reading_time",
            "Estimate how long text takes to read",
            _estimate_reading_time,
            parameters={
                "type": "object",
                "properties": {
                    "text": {"type": "string", "description": "Text to estimate"},
                    "words_per_minute": {"type": "integer", "description": "Reading speed", "default": 200},
                },
                "required": ["text"],
            },
        ),
    ]

    registered: List[str] = []
    for tool in tools:
        registry.register(tool.definition, tool.handler)
        registered.append(tool.definition.name)
    return registered


async def main() -> int:
    registry = ToolRegistry()

    # Show what the server already offers.
    print(f"Built-in tools: {len(registry.list_definitions())}")
    for definition in registry.list_definitions():
        print(f"  - {definition.name}")

    names = register_custom_tools(registry)
    print(f"\nRegistered custom tools: {names}")

    # Exercise each custom tool through the same execute() path the API uses.
    sample = (
        "AgentMesh lets you orchestrate many specialised agents.\n"
        "Each agent can call tools to act on the world."
    )

    wc = await registry.execute("word_count", {"text": sample})
    print(f"\nword_count  -> {wc}")

    slug = await registry.execute("slugify", {"text": "Hello, AgentMesh World!"})
    print(f"slugify     -> {slug!r}")

    rt = await registry.execute(
        "estimate_reading_time", {"text": sample, "words_per_minute": 250}
    )
    print(f"reading_time-> {rt}")

    # Show the custom tools in OpenAI function-calling format (what an LLM sees).
    openai_tools = [
        t for t in registry.get_openai_tools() if t["function"]["name"] in names
    ]
    print(f"\nOpenAI tool schema for custom tools:")
    for tool in openai_tools:
        print(f"  {tool['function']['name']}: {tool['function']['parameters']}")

    return 0


if __name__ == "__main__":
    raise SystemExit(asyncio.run(main()))
