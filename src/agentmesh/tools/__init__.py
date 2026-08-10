"""
AgentMesh Built-in Tools — standard tool library for agents.

Includes:
- File operations (read, write, list)  — :class:`FileOpsTool`
- Web operations (fetch, search)       — :class:`HttpClientTool`, :class:`WebSearchTool`
- Code execution (python, shell)       — :class:`CodeExecutorTool`, :class:`ShellTool`
- Data operations (json, sqlite)       — :class:`DatabaseTool` + registry helpers
- Communication (send_message, query_agent)
- System (get_time, get_env, sleep)

The package is split into focused submodules:

``base``
    :class:`BaseTool`, :class:`ToolResult`, :class:`ToolContext`,
    :class:`ToolPermission`.
``registry``
    :class:`ToolRegistry` and the :func:`get_tool_registry` singleton.
``file_ops`` / ``code_executor`` / ``shell`` / ``http_client`` /
``web_search`` / ``database``
    The individual built-in tool implementations.

Everything is re-exported here so ``from agentmesh.tools import ToolRegistry``
and ``from agentmesh.tools import get_tool_registry`` keep working unchanged.
"""

from __future__ import annotations

from agentmesh.tools.base import BaseTool, ToolContext, ToolPermission, ToolResult
from agentmesh.tools.code_executor import CodeExecutorTool
from agentmesh.tools.database import DatabaseTool
from agentmesh.tools.file_ops import FileOpsTool
from agentmesh.tools.http_client import HttpClientTool
from agentmesh.tools.registry import (
    Handler,
    ToolRegistry,
    get_tool_registry,
    set_tool_registry,
)
from agentmesh.tools.shell import ShellTool
from agentmesh.tools.web_search import MockSearchBackend, SearchBackend, WebSearchTool

__all__ = [
    # base
    "BaseTool",
    "ToolContext",
    "ToolPermission",
    "ToolResult",
    # registry
    "Handler",
    "ToolRegistry",
    "get_tool_registry",
    "set_tool_registry",
    # built-in tools
    "CodeExecutorTool",
    "DatabaseTool",
    "FileOpsTool",
    "HttpClientTool",
    "ShellTool",
    "WebSearchTool",
    "MockSearchBackend",
    "SearchBackend",
]
