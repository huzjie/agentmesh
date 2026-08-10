"""
AgentMesh Tool Registry — register, discover and execute tools.

Maps a :class:`~agentmesh.core.models.ToolDefinition` to either a plain async
handler function or a :class:`~agentmesh.tools.base.BaseTool` instance.

``ToolRegistry`` keeps the historical public API (``register`` /
``get_definition`` / ``list_definitions`` / ``get_openai_tools`` /
``execute``) so the SDK and the ``examples/custom_tool.py`` flow keep working.
In addition:

- :meth:`ToolRegistry.register_tool` registers a :class:`BaseTool` instance.
- :meth:`ToolRegistry.execute` accepts an optional
  :class:`~agentmesh.tools.base.ToolContext`; when supplied, the caller's
  permissions are checked against the tool's ``required_permissions`` before
  dispatch.
"""

from __future__ import annotations

import json
from datetime import datetime
from typing import Any, Awaitable, Callable, Dict, List, Optional

import structlog

from agentmesh.core.exceptions import AuthorizationError, ToolExecutionError
from agentmesh.core.models import ToolDefinition

from agentmesh.tools.base import BaseTool, ToolContext
from agentmesh.tools.code_executor import CodeExecutorTool
from agentmesh.tools.database import DatabaseTool
from agentmesh.tools.file_ops import FileOpsTool
from agentmesh.tools.http_client import HttpClientTool
from agentmesh.tools.shell import ShellTool
from agentmesh.tools.web_search import WebSearchTool

logger = structlog.get_logger("agentmesh.tools.registry")

Handler = Callable[..., Awaitable[Any]]


class ToolRegistry:
    """Registry for all available tools."""

    def __init__(self) -> None:
        self._tools: Dict[str, ToolDefinition] = {}
        self._handlers: Dict[str, Any] = {}
        self._register_builtin_tools()

    # ------------------------------------------------------------------ #
    # built-in registration
    # ------------------------------------------------------------------ #

    def _register_builtin_tools(self) -> None:
        """Register all built-in tools."""
        # File tools
        self.register_tool(
            FileOpsTool(
                name="read_file",
                description="Read the contents of a file",
                operation="read",
            )
        )
        self.register_tool(
            FileOpsTool(
                name="write_file",
                description="Write content to a file",
                operation="write",
            )
        )
        self.register_tool(
            FileOpsTool(
                name="list_files",
                description="List files in a directory",
                operation="list",
            )
        )

        # Web tools
        self.register_tool(
            HttpClientTool(
                name="web_fetch",
                description="Fetch content from a URL",
                method="GET",
                output_limit=5000,
            )
        )
        self.register_tool(WebSearchTool())

        # Code execution tools
        self.register_tool(CodeExecutorTool())
        self.register_tool(ShellTool())
        self.register_tool(HttpClientTool())
        self.register_tool(DatabaseTool())

        # Communication tools
        self.register(
            ToolDefinition(
                name="send_message",
                description="Send a message to another agent",
                parameters={
                    "type": "object",
                    "properties": {
                        "to": {"type": "string", "description": "Recipient agent ID"},
                        "content": {"type": "string", "description": "Message content"},
                    },
                    "required": ["to", "content"],
                },
            ),
            self._send_message,
        )

        # System tools
        self.register(
            ToolDefinition(
                name="get_current_time",
                description="Get the current date and time",
                parameters={"type": "object", "properties": {}},
            ),
            self._get_current_time,
        )

        # Data tools
        self.register(
            ToolDefinition(
                name="parse_json",
                description="Parse a JSON string into an object",
                parameters={
                    "type": "object",
                    "properties": {
                        "json_string": {"type": "string", "description": "JSON string to parse"},
                    },
                    "required": ["json_string"],
                },
            ),
            self._parse_json,
        )

        logger.info("builtin_tools_registered", count=len(self._tools))

    # ------------------------------------------------------------------ #
    # registration / discovery
    # ------------------------------------------------------------------ #

    def register(self, definition: ToolDefinition, handler: Any) -> None:
        """Register a tool definition with an async handler (or BaseTool)."""
        self._tools[definition.name] = definition
        self._handlers[definition.name] = handler

    def register_tool(self, tool: BaseTool) -> None:
        """Register a :class:`BaseTool` instance."""
        self.register(tool.to_definition(), tool)
        logger.debug("tool_registered", tool=tool.name)

    def get_definition(self, name: str) -> Optional[ToolDefinition]:
        """Get a tool definition by name."""
        return self._tools.get(name)

    def list_definitions(self) -> List[ToolDefinition]:
        """List all registered tool definitions."""
        return list(self._tools.values())

    def get_openai_tools(self) -> List[Dict[str, Any]]:
        """Get tools in OpenAI function-calling format."""
        tools = []
        for tool in self._tools.values():
            tools.append({
                "type": "function",
                "function": {
                    "name": tool.name,
                    "description": tool.description,
                    "parameters": tool.parameters,
                },
            })
        return tools

    # ------------------------------------------------------------------ #
    # execution
    # ------------------------------------------------------------------ #

    def _check_permissions(self, definition: ToolDefinition, context: Optional[ToolContext]) -> None:
        """Enforce ``required_permissions`` against the caller's permissions."""
        if context is None or context.permissions is None:
            return
        permissions = set(context.permissions)
        if "admin:*" in permissions:
            return
        missing = [p for p in definition.required_permissions if p not in permissions]
        if missing:
            raise AuthorizationError(
                f"Tool {definition.name!r} requires permissions {missing}; "
                f"caller has {sorted(permissions)}"
            )

    async def execute(
        self,
        name: str,
        params: Dict[str, Any],
        context: Optional[ToolContext] = None,
    ) -> Any:
        """
        Execute a tool by name.

        When ``context`` is provided the caller's permissions are checked
        against the tool's ``required_permissions``.  The return value mirrors
        the historical behaviour: ``BaseTool`` results are unwrapped to their
        ``output`` payload, plain handlers return their raw value.
        """
        handler = self._handlers.get(name)
        if handler is None:
            raise ToolExecutionError(f"Tool not found: {name}", tool_name=name)

        definition = self._tools[name]
        self._check_permissions(definition, context)

        try:
            if isinstance(handler, BaseTool):
                result = await handler.execute(params, context=context)
                return result.output if result is not None else None
            result = await handler(**params)
            logger.debug("tool_executed", tool=name, params=params)
            return result
        except AuthorizationError:
            raise
        except Exception as e:
            logger.error("tool_execution_failed", tool=name, error=str(e))
            raise ToolExecutionError(str(e), tool_name=name)

    # ------------------------------------------------------------------ #
    # legacy built-in handlers
    # ------------------------------------------------------------------ #

    async def _send_message(self, to: str, content: str) -> str:
        # This would integrate with the message bus.
        return f"Message sent to {to}: {content[:100]}"

    async def _get_current_time(self) -> str:
        return datetime.now().isoformat()

    async def _parse_json(self, json_string: str) -> Any:
        try:
            return json.loads(json_string)
        except json.JSONDecodeError as e:
            return f"JSON parse error: {e}"


# Global tool registry
_tool_registry: Optional[ToolRegistry] = None


def get_tool_registry() -> ToolRegistry:
    """Return the process-wide :class:`ToolRegistry`, creating it on first use."""
    global _tool_registry
    if _tool_registry is None:
        _tool_registry = ToolRegistry()
    return _tool_registry


def set_tool_registry(registry: Optional[ToolRegistry]) -> None:
    """Override (or reset with ``None``) the process-wide tool registry."""
    global _tool_registry
    _tool_registry = registry


__all__ = [
    "Handler",
    "ToolRegistry",
    "get_tool_registry",
    "set_tool_registry",
]
