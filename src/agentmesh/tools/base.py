"""
AgentMesh Tool Base — abstract tool contract and shared result/context types.

Defines:
- :class:`ToolPermission` — permission constants a tool may require.
- :class:`ToolResult` — structured result returned by every tool.
- :class:`ToolContext` — runtime context handed to a tool invocation.
- :class:`BaseTool` — abstract base class all built-in and custom tools
  subclass.  ``BaseTool`` subclasses are registered on the
  :class:`~agentmesh.tools.registry.ToolRegistry` through
  :meth:`ToolRegistry.register_tool`.
"""

from __future__ import annotations

import time
from abc import ABC, abstractmethod
from typing import Any, Dict, List, Optional

from pydantic import BaseModel, Field

from agentmesh.core.models import ToolDefinition


class ToolPermission:
    """
    Permission constants a tool can require.

    Every built-in tool currently requires the coarse ``TOOL_EXECUTE``
    permission (the same string used by ``agentmesh.security.Permission``), so
    agent tokens carrying ``tool:execute`` keep working.  The finer-grained
    constants are available for deployments that want tighter control.
    """

    TOOL_EXECUTE = "tool:execute"
    FILE_READ = "file:read"
    FILE_WRITE = "file:write"
    SHELL_EXECUTE = "shell:execute"
    CODE_EXECUTE = "code:execute"
    WEB_FETCH = "web:fetch"
    WEB_SEARCH = "web:search"
    HTTP_REQUEST = "http:request"
    DATABASE_QUERY = "database:query"


class ToolResult(BaseModel):
    """
    Structured result of a tool invocation.

    ``output`` carries the payload the caller cares about (a string, a dict,
    a list...); ``error`` holds the error message when ``success`` is False.
    """

    success: bool = True
    output: Any = None
    error: str = ""
    duration: float = 0.0
    metadata: Dict[str, Any] = Field(default_factory=dict)

    @classmethod
    def ok(cls, output: Any, metadata: Optional[Dict[str, Any]] = None) -> "ToolResult":
        return cls(success=True, output=output, metadata=metadata or {})

    @classmethod
    def failure(cls, error: str, output: Any = None) -> "ToolResult":
        return cls(success=False, output=output, error=error)

    def __str__(self) -> str:  # keep string coercion working for callers
        if self.success:
            return str(self.output)
        return self.error or str(self.output)


class ToolContext(BaseModel):
    """
    Runtime context for a tool invocation.

    ``permissions`` is the permission set of the calling agent; the registry
    uses it to enforce :class:`ToolDefinition.required_permissions` before
    dispatching.  ``sandbox`` may carry a pre-started
    :class:`~agentmesh.sandbox.Sandbox` instance for sandbox-aware tools.
    """

    agent_id: str = ""
    session_id: str = ""
    workflow_id: str = ""
    user_id: str = ""
    permissions: Optional[List[str]] = None
    sandbox: Any = None
    metadata: Dict[str, Any] = Field(default_factory=dict)


class BaseTool(ABC):
    """
    Abstract base class for every AgentMesh tool.

    Subclasses declare their contract through class attributes (``name``,
    ``description``, ``parameters`` JSON schema, ``required_permissions``,
    ``timeout``) and implement :meth:`run`.  :meth:`execute` wraps ``run`` with
    wall-clock timing and exception capture.
    """

    name: str = "base_tool"
    description: str = ""
    parameters: Dict[str, Any] = {}
    required_permissions: List[str] = []
    timeout: int = 60

    def __init__(
        self,
        *,
        name: Optional[str] = None,
        description: Optional[str] = None,
        parameters: Optional[Dict[str, Any]] = None,
        required_permissions: Optional[List[str]] = None,
        timeout: Optional[int] = None,
    ) -> None:
        if name is not None:
            self.name = name
        if description is not None:
            self.description = description
        if parameters is not None:
            self.parameters = parameters
        if required_permissions is not None:
            self.required_permissions = list(required_permissions)
        if timeout is not None:
            self.timeout = int(timeout)

    def to_definition(self) -> ToolDefinition:
        """Describe this tool as a :class:`~agentmesh.core.models.ToolDefinition`."""
        return ToolDefinition(
            name=self.name,
            description=self.description,
            parameters=self.parameters,
            required_permissions=list(self.required_permissions),
            timeout=self.timeout,
        )

    @abstractmethod
    async def run(self, params: Dict[str, Any], context: Optional[ToolContext] = None) -> ToolResult:
        """Execute the tool with ``params`` and return a :class:`ToolResult`."""

    async def execute(self, params: Dict[str, Any], context: Optional[ToolContext] = None) -> ToolResult:
        """
        Run the tool with timing and exception capture.

        Exceptions raised inside :meth:`run` are converted into a failed
        :class:`ToolResult` rather than propagating, matching the behaviour of
        the legacy built-in handlers (which returned error strings).
        """
        started = time.perf_counter()
        try:
            result = await self.run(params, context)
        except Exception as exc:  # noqa: BLE001 - tool isolation
            result = ToolResult(
                success=False,
                output=f"{self.name} execution error: {exc}",
                error=str(exc),
            )
        result.duration = time.perf_counter() - started
        return result

    def __repr__(self) -> str:
        return f"{type(self).__name__}(name={self.name!r})"


__all__ = [
    "BaseTool",
    "ToolContext",
    "ToolPermission",
    "ToolResult",
]
