"""
AgentMesh File Operations Tool — read/write/list within an allowed root.

Every path is resolved against a configurable root directory and any attempt
to escape it (``..``, absolute paths outside the root) is rejected.  Output
formats mirror the historical ``read_file`` / ``write_file`` / ``list_files``
built-in tools so existing callers keep working unchanged.
"""

from __future__ import annotations

from pathlib import Path
from typing import Any, Dict, Optional

import structlog

from agentmesh.core.exceptions import ToolExecutionError

from agentmesh.tools.base import BaseTool, ToolContext, ToolPermission, ToolResult

logger = structlog.get_logger("agentmesh.tools.file_ops")

#: JSON schema shared by the three registered file tool instances.
_READ_PARAMETERS: Dict[str, Any] = {
    "type": "object",
    "properties": {"path": {"type": "string", "description": "Path to the file to read"}},
    "required": ["path"],
}
_WRITE_PARAMETERS: Dict[str, Any] = {
    "type": "object",
    "properties": {
        "path": {"type": "string", "description": "Path to write to"},
        "content": {"type": "string", "description": "Content to write"},
    },
    "required": ["path", "content"],
}
_LIST_PARAMETERS: Dict[str, Any] = {
    "type": "object",
    "properties": {
        "path": {"type": "string", "description": "Directory path"},
        "pattern": {"type": "string", "description": "Glob pattern (e.g. *.py)", "default": "*"},
    },
    "required": ["path"],
}


class FileOpsTool(BaseTool):
    """
    Read, write or list files under an allowed root directory.

    Each registered instance pins one operation:

    - ``read_file``  (operation ``"read"``)
    - ``write_file`` (operation ``"write"``)
    - ``list_files`` (operation ``"list"``)

    The default ``root`` is the process working directory; deployments should
    pass an explicit workspace directory.
    """

    name = "file_ops"
    description = "Read, write or list files within the allowed root directory"
    parameters: Dict[str, Any] = _LIST_PARAMETERS
    required_permissions = [ToolPermission.TOOL_EXECUTE]
    timeout = 30

    def __init__(
        self,
        *,
        operation: str = "list",
        root: Optional[str] = None,
        name: Optional[str] = None,
        description: Optional[str] = None,
        **kwargs: Any,
    ) -> None:
        if operation == "read":
            parameters = _READ_PARAMETERS
        elif operation == "write":
            parameters = _WRITE_PARAMETERS
        else:
            parameters = _LIST_PARAMETERS
            operation = "list"
        super().__init__(name=name, description=description, parameters=parameters, **kwargs)
        self.operation = operation
        self.root = Path(root).resolve() if root else Path.cwd().resolve()

    async def run(self, params: Dict[str, Any], context: Optional[ToolContext] = None) -> ToolResult:
        path = str(params.get("path", "."))
        try:
            if self.operation == "read":
                return await self._read(path)
            if self.operation == "write":
                return await self._write(path, str(params.get("content", "")))
            return await self._list(path, str(params.get("pattern", "*")))
        except ToolExecutionError as exc:
            return ToolResult(success=False, output=f"Error: {exc.message}", error=exc.message)
        except OSError as exc:
            return ToolResult(success=False, output=f"Error: {exc}", error=str(exc))

    async def _read(self, path: str) -> ToolResult:
        target = self._resolve(path)
        if not target.is_file():
            return ToolResult(success=False, output=f"Error: File not found: {path}")
        content = target.read_text(encoding="utf-8", errors="replace")
        return ToolResult(success=True, output=content, metadata={"path": path, "bytes": len(content)})

    async def _write(self, path: str, content: str) -> ToolResult:
        target = self._resolve(path)
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text(content, encoding="utf-8")
        return ToolResult(success=True, output=f"File written: {path} ({len(content)} bytes)")

    async def _list(self, path: str, pattern: str) -> ToolResult:
        directory = self._resolve(path)
        if not directory.exists():
            return ToolResult(success=False, output=f"Error: Directory not found: {path}")
        files = list(directory.glob(pattern))
        entries = [str(f.relative_to(directory)) for f in files[:100]]
        output = "\n".join(entries) if entries else "(empty)"
        return ToolResult(success=True, output=output, metadata={"count": len(entries)})

    def _resolve(self, path: str) -> Path:
        """Resolve ``path`` against the root, refusing traversal outside it."""
        candidate = (self.root / path).resolve()
        if candidate != self.root and self.root not in candidate.parents:
            raise ToolExecutionError(f"Path escapes allowed root: {path}", tool_name=self.name)
        return candidate


__all__ = ["FileOpsTool"]
