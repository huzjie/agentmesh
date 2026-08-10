"""
AgentMesh Code Execution Tool — sandboxed Python execution.

Runs a snippet of Python inside an isolated sandbox created through
:mod:`agentmesh.sandbox` (defaulting to the lightweight process sandbox,
falling back to Docker when configured).  The user code is executed as a
script; the final value of ``result`` (or ``output``) is printed and returned
so the tool output matches the historical ``execute_python`` contract.
"""

from __future__ import annotations

import sys
from typing import Any, Dict, Optional

import structlog

from agentmesh.core.models import SandboxType
from agentmesh.sandbox import SandboxFactory

from agentmesh.tools.base import BaseTool, ToolContext, ToolPermission, ToolResult

logger = structlog.get_logger("agentmesh.tools.code_executor")

#: Trailer appended to user code so ``result`` / ``output`` become visible.
_PRINT_TRAILER = (
    "\n\n_agentmesh_result = globals().get('result', globals().get('output'))\n"
    "if _agentmesh_result is not None:\n"
    "    print(_agentmesh_result)"
)


class CodeExecutorTool(BaseTool):
    """
    Execute Python code inside an isolated sandbox.

    Parameters
    ----------
    code : str
        Python source to execute.
    timeout : int, optional
        Execution timeout in seconds (capped by the sandbox config).
    """

    name = "execute_python"
    description = "Execute Python code in an isolated sandbox and return its output"
    parameters: Dict[str, Any] = {
        "type": "object",
        "properties": {
            "code": {"type": "string", "description": "Python code to execute"},
            "timeout": {"type": "integer", "description": "Execution timeout in seconds", "default": 30},
        },
        "required": ["code"],
    }
    required_permissions = [ToolPermission.TOOL_EXECUTE]
    timeout = 60

    def __init__(
        self,
        *,
        sandbox_type: Optional[SandboxType] = None,
        name: Optional[str] = None,
        description: Optional[str] = None,
        **kwargs: Any,
    ) -> None:
        super().__init__(name=name, description=description, **kwargs)
        self._sandbox_type = sandbox_type

    async def run(self, params: Dict[str, Any], context: Optional[ToolContext] = None) -> ToolResult:
        code = str(params.get("code", "")).strip()
        if not code:
            return ToolResult(success=False, output="Error: No code provided")

        requested_timeout = int(params.get("timeout") or self.timeout)
        timeout = max(1, min(requested_timeout, self.timeout))

        sandbox = SandboxFactory.create(self._sandbox_type or SandboxType.PROCESS)
        try:
            await sandbox.start()
            try:
                result = await sandbox.execute_script(
                    code + _PRINT_TRAILER,
                    interpreter=sys.executable,
                    timeout=timeout,
                )
            finally:
                await sandbox.stop()
        except Exception as exc:  # noqa: BLE001 - sandbox backend failures
            logger.warning("code_execution_setup_failed", error=str(exc))
            return ToolResult(success=False, output=f"Python execution error: {exc}", error=str(exc))

        stdout = (result.get("stdout") or "").strip()
        stderr = (result.get("stderr") or "").strip()
        success = bool(result.get("success"))

        if success:
            output = stdout or stderr or "Code executed successfully (no output)"
        else:
            output = stderr or stdout or f"Exit code: {result.get('exit_code')}"

        return ToolResult(
            success=success,
            output=output,
            error=stderr,
            metadata={"exit_code": result.get("exit_code"), "sandbox": sandbox.sandbox_id},
        )


__all__ = ["CodeExecutorTool"]
