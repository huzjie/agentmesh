"""
Docker-backed sandbox implementation.

``DockerSandbox`` runs each agent inside a throwaway container with a bind-mounted
workspace, a seccomp allow-list (:mod:`agentmesh.sandbox.seccomp`) and CPU/memory
caps (:mod:`agentmesh.sandbox.resource_limiter`).

The synchronous ``docker`` SDK calls are dispatched through
:func:`asyncio.to_thread` so the event loop is never blocked.
"""

from __future__ import annotations

import asyncio
import io
import shlex
import tarfile
import time
from pathlib import Path
from typing import Any, Dict, List, Optional

import structlog

from agentmesh.core.config import get_config
from agentmesh.core.exceptions import SandboxError
from agentmesh.sandbox import Sandbox
from agentmesh.sandbox.resource_limiter import ResourceLimit, ResourceLimiter, parse_size
from agentmesh.sandbox.seccomp import SeccompPreset, SeccompProfile, build_profile, is_seccomp_supported

logger = structlog.get_logger("agentmesh.sandbox.docker")

#: Container-side mount point for the sandbox workspace.
WORKSPACE_MOUNT = "/workspace"


def is_docker_available() -> bool:
    """Whether the ``docker`` SDK is importable and the daemon answers a ping."""
    try:
        import docker
    except ImportError:
        return False
    try:
        client = docker.from_env()
        client.ping()
        return True
    except Exception:
        return False


class DockerSandbox(Sandbox):
    """
    Docker-based sandbox with full isolation.
    Requires Docker daemon running on the host.
    """

    def __init__(
        self,
        sandbox_id: Optional[str] = None,
        image: Optional[str] = None,
        seccomp: SeccompPreset | str | None = None,
        limit: Optional[ResourceLimit] = None,
        network: Optional[str] = None,
        environment: Optional[Dict[str, str]] = None,
        read_only_rootfs: bool = True,
    ):
        super().__init__(sandbox_id)
        self._config = get_config().sandbox.docker
        self._container_id: Optional[str] = None
        self._docker = None
        self._image = image or self._config.image
        self._network = network if network is not None else self._config.network
        self._environment = dict(environment or {})
        self._read_only_rootfs = read_only_rootfs
        self._limiter = ResourceLimiter(limit or ResourceLimit.from_config("docker"), runtime="docker")
        self._profile: Optional[SeccompProfile] = (
            build_profile(seccomp) if seccomp is not None else None
        )
        self._profile_path: Optional[Path] = None
        self._exec_count = 0

    # ------------------------------------------------------------------ #
    # lifecycle
    # ------------------------------------------------------------------ #

    async def start(self) -> None:
        try:
            import docker

            self._docker = docker.from_env()
        except ImportError:
            raise SandboxError(
                "docker Python package not installed. Install with: pip install docker",
                sandbox_id=self.sandbox_id,
            )
        except Exception as e:
            raise SandboxError(f"Docker connection failed: {e}", sandbox_id=self.sandbox_id)

        workspace = self._create_workspace()

        try:
            container = await asyncio.to_thread(
                self._docker.containers.run,
                self._image,
                **self._run_kwargs(workspace),
            )
            self._container_id = container.id
            self._started = True
            logger.info(
                "docker_sandbox_started",
                sandbox_id=self.sandbox_id,
                container_id=self._container_id[:12],
                image=self._image,
                limits=self._limiter.limit.describe(),
            )
        except Exception as e:
            self._cleanup_workspace()
            self._cleanup_profile()
            raise SandboxError(f"Docker container creation failed: {e}", sandbox_id=self.sandbox_id)

    def _run_kwargs(self, workspace: Path) -> Dict[str, Any]:
        """Assemble the keyword arguments for ``containers.run``."""
        kwargs: Dict[str, Any] = {
            "command": "sleep infinity",
            "detach": True,
            "remove": True,
            "network": self._network,
            "mem_limit": self._config.memory_limit,
            "nano_cpus": int(self._config.cpu_limit * 1e9),
            "volumes": {str(workspace): {"bind": WORKSPACE_MOUNT, "mode": "rw"}},
            "working_dir": WORKSPACE_MOUNT,
            "name": f"agentmesh-{self.sandbox_id}",
            "environment": {"HOME": WORKSPACE_MOUNT, "PYTHONDONTWRITEBYTECODE": "1", **self._environment},
            "cap_drop": ["ALL"],
            "security_opt": ["no-new-privileges:true"],
        }
        kwargs.update(self._limiter.docker_kwargs())

        if self._read_only_rootfs:
            kwargs["read_only"] = True
            kwargs["tmpfs"] = {"/tmp": "rw,size=64m,mode=1777"}

        if self._profile is not None:
            if is_seccomp_supported():
                self._profile_path = self._profile.write()
                kwargs["security_opt"].append(f"seccomp={self._profile_path}")
            else:
                logger.warning("seccomp_unsupported_on_host", sandbox_id=self.sandbox_id)
        return kwargs

    async def stop(self) -> None:
        if self._container_id and self._docker:
            try:
                container = await asyncio.to_thread(self._docker.containers.get, self._container_id)
                await asyncio.to_thread(container.stop, timeout=10)
                logger.info("docker_sandbox_stopped", sandbox_id=self.sandbox_id)
            except Exception as e:
                logger.warning("docker_stop_failed", error=str(e))

        self._started = False
        self._container_id = None
        self._cleanup_workspace()
        self._cleanup_profile()

    def _cleanup_profile(self) -> None:
        """Remove the generated seccomp JSON file, if any."""
        if self._profile_path and self._profile_path.exists():
            try:
                self._profile_path.unlink()
            except OSError:
                pass
        self._profile_path = None

    # ------------------------------------------------------------------ #
    # execution
    # ------------------------------------------------------------------ #

    async def execute(self, command: str, timeout: int = 60) -> Dict[str, Any]:
        if not self._started or not self._container_id or not self._docker:
            raise SandboxError("Docker sandbox not started", sandbox_id=self.sandbox_id)

        started = time.perf_counter()
        effective = min(timeout, self._config.timeout)
        prefix = self._limiter.ulimit_prefix()
        shell_command = ["/bin/sh", "-c", f"{prefix}cd {WORKSPACE_MOUNT} && {command}"]

        try:
            container = await asyncio.to_thread(self._docker.containers.get, self._container_id)
            exec_result = await asyncio.wait_for(
                asyncio.to_thread(
                    container.exec_run,
                    shell_command,
                    stdout=True,
                    stderr=True,
                    demux=True,
                    workdir=WORKSPACE_MOUNT,
                ),
                timeout=effective,
            )
        except asyncio.TimeoutError:
            logger.warning("docker_exec_timeout", sandbox_id=self.sandbox_id, timeout=effective)
            return {
                "exit_code": -1,
                "stdout": "",
                "stderr": f"Command timed out after {effective}s",
                "success": False,
                "duration": time.perf_counter() - started,
            }
        except Exception as e:
            return {
                "exit_code": -1,
                "stdout": "",
                "stderr": str(e),
                "success": False,
                "duration": time.perf_counter() - started,
            }

        self._exec_count += 1
        stdout, stderr = self._split_output(exec_result.output)
        return {
            "exit_code": exec_result.exit_code,
            "stdout": stdout,
            "stderr": stderr,
            "success": exec_result.exit_code == 0,
            "duration": time.perf_counter() - started,
        }

    @staticmethod
    def _split_output(output: Any) -> tuple[str, str]:
        """Normalize ``exec_run`` output (demuxed tuple or raw bytes)."""
        def _decode(chunk: Any) -> str:
            if not chunk:
                return ""
            if isinstance(chunk, bytes):
                return chunk.decode("utf-8", errors="replace")
            return str(chunk)

        if isinstance(output, tuple):
            return _decode(output[0]), _decode(output[1] if len(output) > 1 else b"")
        return _decode(output), ""

    async def execute_script(
        self, script: str, interpreter: str = "python3", timeout: int = 60, filename: str = ""
    ) -> Dict[str, Any]:
        """Write ``script`` into the workspace and run it with ``interpreter``."""
        name = filename or f"script_{self._exec_count}.txt"
        await self.write_file(name, script)
        return await self.execute(f"{interpreter} {shlex.quote(name)}", timeout=timeout)

    # ------------------------------------------------------------------ #
    # filesystem
    # ------------------------------------------------------------------ #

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
        """List workspace-relative paths under ``path``."""
        if not self._workspace:
            raise SandboxError("Workspace not created", sandbox_id=self.sandbox_id)
        root = self._resolve(path)
        if not root.exists():
            return []
        base = self._workspace.resolve()
        return sorted(str(p.relative_to(base)) for p in root.rglob("*") if p.is_file())

    async def put_archive(self, files: Dict[str, str], dest: str = WORKSPACE_MOUNT) -> None:
        """
        Upload several files into the running container in a single tar stream.

        Useful when the workspace bind mount is unavailable (rootless/remote Docker).
        """
        if not self._started or not self._container_id or not self._docker:
            raise SandboxError("Docker sandbox not started", sandbox_id=self.sandbox_id)

        buffer = io.BytesIO()
        with tarfile.open(fileobj=buffer, mode="w") as tar:
            for name, content in files.items():
                data = content.encode("utf-8")
                info = tarfile.TarInfo(name=name.lstrip("/"))
                info.size = len(data)
                info.mode = 0o644
                tar.addfile(info, io.BytesIO(data))
        buffer.seek(0)

        container = await asyncio.to_thread(self._docker.containers.get, self._container_id)
        ok = await asyncio.to_thread(container.put_archive, dest, buffer.getvalue())
        if not ok:
            raise SandboxError("Failed to upload archive into container", sandbox_id=self.sandbox_id)

    def _resolve(self, path: str) -> Path:
        """Resolve a sandbox-relative path, refusing traversal outside the workspace."""
        assert self._workspace is not None
        candidate = (self._workspace / path.lstrip("/")).resolve()
        workspace = self._workspace.resolve()
        if workspace != candidate and workspace not in candidate.parents:
            raise SandboxError(f"Path escapes sandbox workspace: {path}", sandbox_id=self.sandbox_id)
        return candidate

    # ------------------------------------------------------------------ #
    # introspection
    # ------------------------------------------------------------------ #

    async def logs(self, tail: int = 200) -> str:
        """Fetch the container's combined stdout/stderr log."""
        if not self._container_id or not self._docker:
            return ""
        try:
            container = await asyncio.to_thread(self._docker.containers.get, self._container_id)
            raw = await asyncio.to_thread(container.logs, tail=tail)
            return raw.decode("utf-8", errors="replace") if isinstance(raw, bytes) else str(raw)
        except Exception as e:
            logger.warning("docker_logs_failed", error=str(e))
            return ""

    async def stats(self) -> Dict[str, Any]:
        """Point-in-time CPU/memory statistics for the container."""
        if not self._container_id or not self._docker:
            return {}
        try:
            container = await asyncio.to_thread(self._docker.containers.get, self._container_id)
            raw = await asyncio.to_thread(container.stats, stream=False)
        except Exception as e:
            logger.warning("docker_stats_failed", error=str(e))
            return {}

        memory = raw.get("memory_stats", {}) or {}
        cpu = raw.get("cpu_stats", {}) or {}
        limit = memory.get("limit") or parse_size(self._config.memory_limit, 0)
        usage = memory.get("usage", 0)
        return {
            "memory_usage_bytes": usage,
            "memory_limit_bytes": limit,
            "memory_percent": round(usage / limit * 100, 2) if limit else 0.0,
            "cpu_total_usage": (cpu.get("cpu_usage", {}) or {}).get("total_usage", 0),
            "online_cpus": cpu.get("online_cpus", 0),
            "exec_count": self._exec_count,
        }

    @property
    def container_id(self) -> Optional[str]:
        """The Docker container id, if the sandbox is running."""
        return self._container_id

    @property
    def image(self) -> str:
        """The image this sandbox runs."""
        return self._image

    @property
    def seccomp_profile(self) -> Optional[SeccompProfile]:
        """The seccomp profile applied to the container, if any."""
        return self._profile

    def describe(self) -> Dict[str, Any]:
        """Summary suitable for the ``/sandboxes`` API."""
        return {
            "sandbox_id": self.sandbox_id,
            "type": "docker",
            "image": self._image,
            "network": self._network,
            "running": self._started,
            "container_id": (self._container_id or "")[:12],
            "created_at": self._created_at.isoformat(),
            "exec_count": self._exec_count,
            "limits": self._limiter.describe(),
            "seccomp": self._profile.describe() if self._profile else None,
        }

    async def __aenter__(self) -> "DockerSandbox":
        await self.start()
        return self

    async def __aexit__(self, exc_type, exc, tb) -> None:
        await self.stop()


__all__ = ["DockerSandbox", "WORKSPACE_MOUNT", "is_docker_available"]
