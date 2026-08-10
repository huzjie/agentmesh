"""
AgentMesh Sandbox — Isolated execution environments for AI agents.

Supports multiple sandbox backends:
- Docker: containerized execution with resource limits
- Process: subprocess-based execution with memory limits
- Kubernetes: pod-based execution for scale
- Remote: external sandbox service

Each sandbox provides:
- Isolated filesystem
- Network controls
- Resource limits (CPU, memory, time)
- Tool execution capability
- Security boundary

Submodules:

``docker_sandbox``
    :class:`DockerSandbox` — container isolation with seccomp + cgroup limits.
``seccomp``
    Syscall allow-list profile generation for container runtimes.
``resource_limiter``
    CPU/memory/timeout envelopes for both process and Docker backends.

``Sandbox``, ``ProcessSandbox`` and ``SandboxFactory`` remain defined here; the
Docker implementation is re-exported from :mod:`agentmesh.sandbox.docker_sandbox`
so ``from agentmesh.sandbox import DockerSandbox`` keeps working.
"""

from __future__ import annotations

import asyncio
import os
import shutil
import sys
import tempfile
import time
import uuid
from abc import ABC, abstractmethod
from contextlib import asynccontextmanager
from datetime import datetime
from pathlib import Path
from typing import Any, AsyncIterator, Dict, List, Optional

import structlog

from agentmesh.core.config import get_config
from agentmesh.core.exceptions import SandboxError
from agentmesh.core.models import SandboxType
from agentmesh.sandbox.resource_limiter import (
    HAS_RLIMIT,
    ResourceLimit,
    ResourceLimiter,
    ResourceMonitor,
    ResourceUsage,
    format_size,
    parse_size,
)
from agentmesh.sandbox.seccomp import (
    SeccompAction,
    SeccompPreset,
    SeccompProfile,
    SeccompRule,
    build_profile,
    is_seccomp_supported,
    networked_profile,
    standard_profile,
    strict_profile,
)

logger = structlog.get_logger("agentmesh.sandbox")


class Sandbox(ABC):
    """Abstract base class for all sandbox implementations."""

    def __init__(self, sandbox_id: Optional[str] = None):
        self.sandbox_id = sandbox_id or f"sandbox-{uuid.uuid4().hex[:12]}"
        self._workspace: Optional[Path] = None
        self._started = False
        self._created_at = datetime.utcnow()

    @abstractmethod
    async def start(self) -> None:
        """Start the sandbox environment."""
        ...

    @abstractmethod
    async def stop(self) -> None:
        """Stop and clean up the sandbox."""
        ...

    @abstractmethod
    async def execute(self, command: str, timeout: int = 60) -> Dict[str, Any]:
        """Execute a command inside the sandbox."""
        ...

    @abstractmethod
    async def write_file(self, path: str, content: str) -> None:
        """Write a file inside the sandbox."""
        ...

    @abstractmethod
    async def read_file(self, path: str) -> str:
        """Read a file from inside the sandbox."""
        ...

    @property
    def is_running(self) -> bool:
        return self._started

    def _create_workspace(self) -> Path:
        """Create a temporary workspace directory."""
        workspace = Path(tempfile.mkdtemp(prefix=f"agentmesh-{self.sandbox_id}-"))
        self._workspace = workspace
        return workspace

    def _cleanup_workspace(self) -> None:
        """Clean up the workspace directory."""
        if self._workspace and self._workspace.exists():
            shutil.rmtree(self._workspace, ignore_errors=True)

    @property
    def workspace(self) -> Optional[Path]:
        """The host path backing this sandbox's workspace."""
        return self._workspace

    @property
    def created_at(self) -> datetime:
        """When the sandbox object was constructed."""
        return self._created_at

    def describe(self) -> Dict[str, Any]:
        """Summary suitable for API responses."""
        return {
            "sandbox_id": self.sandbox_id,
            "type": type(self).__name__,
            "running": self._started,
            "workspace": str(self._workspace) if self._workspace else None,
            "created_at": self._created_at.isoformat(),
        }

    async def __aenter__(self) -> "Sandbox":
        await self.start()
        return self

    async def __aexit__(self, exc_type, exc, tb) -> None:
        await self.stop()


class ProcessSandbox(Sandbox):
    """
    Subprocess-based sandbox.
    Lightweight, suitable for trusted code execution.

    Applies POSIX ``setrlimit`` caps (CPU seconds, address space, open files,
    process count) through :class:`~agentmesh.sandbox.resource_limiter.ResourceLimiter`
    where the platform supports it, and always enforces the wall-clock timeout.
    """

    def __init__(self, sandbox_id: Optional[str] = None, limit: Optional[ResourceLimit] = None):
        super().__init__(sandbox_id)
        self._config = get_config().sandbox.process
        self._process: Optional[asyncio.subprocess.Process] = None
        self._limiter = ResourceLimiter(limit or ResourceLimit.from_config("process"), runtime="process")
        self._env: Dict[str, str] = {}
        self._exec_count = 0

    async def start(self) -> None:
        workspace = self._create_workspace()
        self._env = {
            "HOME": str(workspace),
            "TMPDIR": str(workspace),
            "PATH": os.environ.get("PATH", ""),
            "PYTHONDONTWRITEBYTECODE": "1",
            "AGENTMESH_SANDBOX_ID": self.sandbox_id,
        }
        self._started = True
        logger.info(
            "process_sandbox_started",
            sandbox_id=self.sandbox_id,
            limits=self._limiter.limit.describe(),
        )

    async def stop(self) -> None:
        if self._process and self._process.returncode is None:
            self._process.kill()
            await self._process.wait()
        self._process = None
        self._started = False
        self._cleanup_workspace()
        logger.info("process_sandbox_stopped", sandbox_id=self.sandbox_id)

    async def execute(self, command: str, timeout: int = 60) -> Dict[str, Any]:
        if not self._started:
            raise SandboxError("Sandbox not started", sandbox_id=self.sandbox_id)

        process: Optional[asyncio.subprocess.Process] = None
        effective = min(timeout, self._config.timeout)
        started = time.perf_counter()

        try:
            process = await asyncio.create_subprocess_shell(
                command,
                stdout=asyncio.subprocess.PIPE,
                stderr=asyncio.subprocess.PIPE,
                cwd=str(self._workspace) if self._workspace else None,
                env=self._env or None,
                preexec_fn=self._limiter.preexec_fn(),
            )
            self._process = process

            async with ResourceMonitor(pid=process.pid) as monitor:
                stdout, stderr = await asyncio.wait_for(process.communicate(), timeout=effective)

            self._exec_count += 1
            usage = self._limiter.check(monitor.usage)
            return {
                "exit_code": process.returncode,
                "stdout": stdout.decode("utf-8", errors="replace") if stdout else "",
                "stderr": stderr.decode("utf-8", errors="replace") if stderr else "",
                "success": process.returncode == 0,
                "duration": time.perf_counter() - started,
                "usage": usage.as_dict(),
            }
        except asyncio.TimeoutError:
            if process:
                process.kill()
                await process.wait()
            return {
                "exit_code": -1,
                "stdout": "",
                "stderr": f"Command timed out after {effective}s",
                "success": False,
                "duration": time.perf_counter() - started,
            }
        finally:
            self._process = None

    async def execute_script(
        self, script: str, interpreter: str = sys.executable, timeout: int = 60, filename: str = ""
    ) -> Dict[str, Any]:
        """Write ``script`` into the workspace and execute it with ``interpreter``."""
        name = filename or f"script_{self._exec_count}.py"
        await self.write_file(name, script)
        return await self.execute(f'"{interpreter}" "{name}"', timeout=timeout)

    async def write_file(self, path: str, content: str) -> None:
        if not self._workspace:
            raise SandboxError("Workspace not created", sandbox_id=self.sandbox_id)
        full_path = self._resolve(path)
        full_path.parent.mkdir(parents=True, exist_ok=True)
        await asyncio.to_thread(full_path.write_text, content, encoding="utf-8")

    async def read_file(self, path: str) -> str:
        if not self._workspace:
            raise SandboxError("Workspace not created", sandbox_id=self.sandbox_id)
        full_path = self._resolve(path)
        if not full_path.exists():
            raise SandboxError(f"File not found in sandbox: {path}", sandbox_id=self.sandbox_id)
        return await asyncio.to_thread(full_path.read_text, encoding="utf-8")

    async def list_files(self, path: str = ".") -> List[str]:
        """List workspace-relative file paths under ``path``."""
        if not self._workspace:
            raise SandboxError("Workspace not created", sandbox_id=self.sandbox_id)
        root = self._resolve(path)
        if not root.exists():
            return []
        base = self._workspace.resolve()
        return sorted(str(p.relative_to(base)) for p in root.rglob("*") if p.is_file())

    def _resolve(self, path: str) -> Path:
        """Resolve a sandbox-relative path, refusing traversal outside the workspace."""
        assert self._workspace is not None
        candidate = (self._workspace / path.lstrip("/")).resolve()
        workspace = self._workspace.resolve()
        if workspace != candidate and workspace not in candidate.parents:
            raise SandboxError(f"Path escapes sandbox workspace: {path}", sandbox_id=self.sandbox_id)
        return candidate

    def describe(self) -> Dict[str, Any]:
        return {**super().describe(), "exec_count": self._exec_count, "limits": self._limiter.describe()}


# Imported after the base classes so that ``docker_sandbox`` can subclass ``Sandbox``.
from agentmesh.sandbox.docker_sandbox import (  # noqa: E402
    WORKSPACE_MOUNT,
    DockerSandbox,
    is_docker_available,
)


class SandboxFactory:
    """Factory for creating sandbox instances."""

    _registry: Dict[SandboxType, type] = {
        SandboxType.DOCKER: DockerSandbox,
        SandboxType.PROCESS: ProcessSandbox,
    }

    @classmethod
    def create(cls, sandbox_type: SandboxType, sandbox_id: Optional[str] = None) -> Sandbox:
        """Create a sandbox instance of the specified type."""
        sandbox_cls = cls._registry.get(sandbox_type)
        if sandbox_cls is None:
            raise SandboxError(f"Unknown sandbox type: {sandbox_type}")
        return sandbox_cls(sandbox_id=sandbox_id)

    @classmethod
    def register(cls, sandbox_type: SandboxType, sandbox_cls: type) -> None:
        """Register a custom sandbox implementation."""
        cls._registry[sandbox_type] = sandbox_cls

    @classmethod
    def create_default(cls, sandbox_id: Optional[str] = None) -> Sandbox:
        """
        Create a sandbox using ``config.sandbox.default_runtime``.

        Falls back to :class:`ProcessSandbox` when the configured runtime is
        Docker but no daemon is reachable, so local development still works.
        """
        runtime = get_config().sandbox.default_runtime
        try:
            sandbox_type = SandboxType(runtime)
        except ValueError:
            raise SandboxError(f"Unknown sandbox runtime in config: {runtime}")

        if sandbox_type is SandboxType.DOCKER and not is_docker_available():
            logger.warning("docker_unavailable_falling_back_to_process", requested=runtime)
            sandbox_type = SandboxType.PROCESS
        return cls.create(sandbox_type, sandbox_id=sandbox_id)

    @classmethod
    def available_types(cls) -> List[str]:
        """Sandbox runtimes that are registered and usable on this host."""
        usable = []
        for sandbox_type in cls._registry:
            if sandbox_type is SandboxType.DOCKER and not is_docker_available():
                continue
            usable.append(sandbox_type.value)
        return sorted(usable)

    @classmethod
    def registered_types(cls) -> List[str]:
        """All registered runtimes, regardless of host support."""
        return sorted(t.value for t in cls._registry)


@asynccontextmanager
async def sandbox_session(
    sandbox_type: Optional[SandboxType] = None, sandbox_id: Optional[str] = None
) -> AsyncIterator[Sandbox]:
    """
    Async context manager yielding a started sandbox and guaranteeing cleanup.

    Example::

        async with sandbox_session(SandboxType.PROCESS) as box:
            result = await box.execute("echo hello")
    """
    sandbox = (
        SandboxFactory.create(sandbox_type, sandbox_id=sandbox_id)
        if sandbox_type is not None
        else SandboxFactory.create_default(sandbox_id=sandbox_id)
    )
    await sandbox.start()
    try:
        yield sandbox
    finally:
        await sandbox.stop()


__all__ = [
    # core abstractions
    "Sandbox",
    "ProcessSandbox",
    "DockerSandbox",
    "SandboxFactory",
    "sandbox_session",
    "WORKSPACE_MOUNT",
    "is_docker_available",
    # resource limiting
    "ResourceLimit",
    "ResourceLimiter",
    "ResourceMonitor",
    "ResourceUsage",
    "HAS_RLIMIT",
    "format_size",
    "parse_size",
    # seccomp
    "SeccompAction",
    "SeccompPreset",
    "SeccompProfile",
    "SeccompRule",
    "build_profile",
    "is_seccomp_supported",
    "networked_profile",
    "standard_profile",
    "strict_profile",
]
