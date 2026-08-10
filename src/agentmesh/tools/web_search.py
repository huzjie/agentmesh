"""
AgentMesh Web Search Tool — pluggable search backend.

The tool itself is backend-agnostic: callers inject any object exposing a
``search(query, limit)`` method (sync or async), or a plain callable.  A
:class:`MockSearchBackend` is provided as the offline default so the tool
always works; deployments wire in a real backend (Tavily, Brave, SearXNG...).
"""

from __future__ import annotations

import asyncio
from abc import ABC, abstractmethod
from typing import Any, Callable, Dict, List, Optional, Union

import structlog

from agentmesh.tools.base import BaseTool, ToolContext, ToolPermission, ToolResult

logger = structlog.get_logger("agentmesh.tools.web_search")


class SearchBackend(ABC):
    """Interface implemented by every search backend."""

    @abstractmethod
    async def search(self, query: str, limit: int = 5) -> List[Dict[str, Any]]:
        """Return up to ``limit`` ``{title, url, snippet}`` results."""


class MockSearchBackend(SearchBackend):
    """Offline backend returning a single canned result."""

    async def search(self, query: str, limit: int = 5) -> List[Dict[str, Any]]:
        return [
            {
                "title": "Mock search result",
                "url": "",
                "snippet": f"Mock search result for: {query}",
            }
        ]


BackendLike = Union[SearchBackend, Callable[..., Any], Any]


class WebSearchTool(BaseTool):
    """
    Search the web through a pluggable backend.

    The backend may be:

    - a :class:`SearchBackend` instance,
    - any object with a ``search(query, limit)`` method (sync or async),
    - a plain callable ``backend(query, limit)``.

    Parameters
    ----------
    query : str
        Search query.
    limit : int, optional
        Maximum number of results (default 5).
    """

    name = "web_search"
    description = "Search the web for information using a pluggable search backend"
    parameters: Dict[str, Any] = {
        "type": "object",
        "properties": {
            "query": {"type": "string", "description": "Search query"},
            "limit": {"type": "integer", "description": "Maximum number of results", "default": 5},
        },
        "required": ["query"],
    }
    required_permissions = [ToolPermission.TOOL_EXECUTE]
    timeout = 30

    def __init__(
        self,
        *,
        backend: Optional[BackendLike] = None,
        name: Optional[str] = None,
        description: Optional[str] = None,
        **kwargs: Any,
    ) -> None:
        super().__init__(name=name, description=description, **kwargs)
        self._backend = backend or MockSearchBackend()

    async def run(self, params: Dict[str, Any], context: Optional[ToolContext] = None) -> ToolResult:
        query = str(params.get("query", "")).strip()
        if not query:
            return ToolResult(success=False, output="Error: No query provided")
        limit = max(1, min(int(params.get("limit") or 5), 50))

        try:
            results = await self._invoke_backend(query, limit)
        except Exception as exc:  # noqa: BLE001 - backend isolation
            logger.warning("web_search_failed", error=str(exc))
            return ToolResult(success=False, output=f"Search error: {exc}", error=str(exc))

        return ToolResult(success=True, output=results, metadata={"count": len(results)})

    async def _invoke_backend(self, query: str, limit: int) -> List[Dict[str, Any]]:
        backend = self._backend
        if isinstance(backend, SearchBackend) or hasattr(backend, "search"):
            result = backend.search(query, limit=limit)
        elif callable(backend):
            result = backend(query, limit)
        else:
            raise TypeError(f"Unsupported search backend: {type(backend).__name__}")

        if asyncio.iscoroutine(result):
            result = await result
        return list(result)


__all__ = ["MockSearchBackend", "SearchBackend", "WebSearchTool"]
