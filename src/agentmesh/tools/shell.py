"""
AgentMesh Shell Tool — restricted command runner.

Commands are executed inside a :class:`~agentmesh.sandbox.ProcessSandbox` so
they run with a throwaway working directory, resource limits and a wall-clock
timeout.  A small denylist blocks obviously destructive commands before they
ever reach the sandbox.  Output is truncated to keep it LLM-friendly.
"""

from __future__ import annotations

from typing import Any, Dict, Optional

import structlog

from agentmesh.core.models import SandboxType
from agentmesh.sandbox import SandboxFactory

from agentmesh.tools.base import BaseTool, ToolContext, ToolPermission, ToolResult

logger = structlog.get_logger("agentmesh.tools.shell")

#: Substrings that indicate an obviously destructive command.
_BLOCKED_FRAGMENTS = (
    "rm -rf /",
    "rm -fr /",
    "mkfs.",
    "dd if=/dev/",
    ":(){",
    "shutdown",
    "reboot",
    "init 0",
    "> /dev/sda",
)


class ShellTool(BaseTool):
    """
    Execute a restricted shell command inside a sandbox.

    Parameters
    ----------
    command : str
        Shell command to execute.
    timeout : int, optional
        Execution timeout in seconds (capped by the sandbox config).
    """

    name = "execute_shell"
    description = "Execute a restricted shell command and return its output"
    parameters: Dict[str, Any] = {
        "type": "object",
        "properties": {
            "command": {"type": "string", "description": "Shell command to execute"},
            "timeout": {"type": "integer", "description": "Execution timeout in seconds", "default": 30},
        },
        "required": ["command"],
    }
    required_permissions = [ToolPermission.TOOL_EXECUTE]
    timeout = 60

    async def run(self, params: Dict[str, Any], context: Optional[ToolContext] = None) -> ToolResult:
        command = str(params.get("command", "")).strip()
        if not command:
            return ToolResult(success=False, output="Error: No command provided")

        lowered = command.lower()
        if any(fragment in lowered for fragment in _BLOCKED_FRAGMENTS):
            return ToolResult(success=False, output="Error: Command blocked by security policy")

        requested_timeout = int(params.get("timeout") or self.timeout)
        timeout = max(1, min(requested_timeout, self.timeout))

        sandbox = SandboxFactory.create(SandboxType.PROCESS)
        try:
            await sandbox.start()
            try:
                result = await sandbox.execute(command, timeout=timeout)
            finally:
                await sandbox.stop()
        except Exception as exc:  # noqa: BLE001 - sandbox backend failures
            logger.warning("shell_execution_setup_failed", error=str(exc))
            return ToolResult(success=False, output=f"Shell execution error: {exc}", error=str(exc))

        stdout = (result.get("stdout") or "").strip()
        stderr = (result.get("stderr") or "").strip()
        success = bool(result.get("success"))

        output = stdout or stderr or f"Exit code: {result.get('exit_code')}"
        output = output[:2000]

        return ToolResult(
            success=success,
            output=output,
            error=stderr,
            metadata={"exit_code": result.get("exit_code"), "sandbox": sandbox.sandbox_id},
        )


__all__ = ["ShellTool"]
