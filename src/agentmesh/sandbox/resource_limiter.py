"""
Resource limiting for sandboxed agent execution.

Provides a portable :class:`ResourceLimit` description plus a
:class:`ResourceLimiter` that knows how to translate limits into:

- POSIX ``resource.setrlimit`` calls for :class:`ProcessSandbox`
  (applied in the child via ``preexec_fn``),
- Docker ``run`` keyword arguments for :class:`DockerSandbox`,
- ``ulimit`` shell prefixes when only a shell is available.

On Windows the ``resource`` module is unavailable; limits degrade gracefully to
timeout enforcement plus best-effort monitoring via :class:`ResourceMonitor`.
"""

from __future__ import annotations

import asyncio
import os
import re
import sys
import time
from dataclasses import dataclass, field
from typing import Any, Callable, Dict, Optional

import structlog

from agentmesh.core.config import get_config
from agentmesh.core.exceptions import SandboxError

logger = structlog.get_logger("agentmesh.sandbox.resource_limiter")

try:  # POSIX only
    import resource as _resource
except ImportError:  # pragma: no cover - Windows
    _resource = None  # type: ignore[assignment]

HAS_RLIMIT = _resource is not None

_SIZE_UNITS = {
    "b": 1,
    "k": 1024,
    "kb": 1024,
    "m": 1024**2,
    "mb": 1024**2,
    "g": 1024**3,
    "gb": 1024**3,
}
_SIZE_RE = re.compile(r"^\s*(\d+(?:\.\d+)?)\s*([a-zA-Z]*)\s*$")


def parse_size(value: Any, default: int = 0) -> int:
    """
    Parse a human size string (``"512m"``, ``"1.5g"``, ``2048``) into bytes.

    Unknown or empty values fall back to ``default``.
    """
    if value is None or value == "":
        return default
    if isinstance(value, (int, float)):
        return int(value)
    match = _SIZE_RE.match(str(value))
    if not match:
        return default
    amount, unit = match.groups()
    factor = _SIZE_UNITS.get(unit.lower(), 1) if unit else 1
    return int(float(amount) * factor)


def format_size(num_bytes: int) -> str:
    """Render a byte count using the Docker-style short suffixes."""
    for suffix, factor in (("g", 1024**3), ("m", 1024**2), ("k", 1024)):
        if num_bytes >= factor and num_bytes % factor == 0:
            return f"{num_bytes // factor}{suffix}"
    return str(num_bytes)


@dataclass
class ResourceLimit:
    """
    Declarative resource envelope for one sandboxed execution.

    All fields are optional; ``None``/``0`` means "do not constrain".
    """

    cpu_seconds: Optional[int] = None
    memory_bytes: Optional[int] = None
    wall_timeout: Optional[float] = None
    max_processes: Optional[int] = None
    max_open_files: Optional[int] = None
    max_file_size_bytes: Optional[int] = None
    max_core_size_bytes: int = 0
    cpu_shares: Optional[float] = None
    pids_limit: Optional[int] = None

    @classmethod
    def from_config(cls, runtime: str = "process") -> "ResourceLimit":
        """Build the default limit envelope from ``config.sandbox``."""
        config = get_config().sandbox
        if runtime == "docker":
            return cls(
                cpu_seconds=config.docker.timeout,
                memory_bytes=parse_size(config.docker.memory_limit, 512 * 1024**2),
                wall_timeout=float(config.docker.timeout),
                cpu_shares=config.docker.cpu_limit,
                pids_limit=256,
            )
        return cls(
            cpu_seconds=config.process.timeout,
            memory_bytes=config.process.max_memory_mb * 1024**2,
            wall_timeout=float(config.process.timeout),
            max_processes=64,
            max_open_files=256,
            max_file_size_bytes=256 * 1024**2,
        )

    @classmethod
    def unrestricted(cls) -> "ResourceLimit":
        """An empty envelope — useful for trusted local development."""
        return cls(max_core_size_bytes=0)

    def merge(self, override: Optional["ResourceLimit"]) -> "ResourceLimit":
        """Return a copy where every set field of ``override`` wins."""
        if override is None:
            return self
        merged = ResourceLimit(**self.as_dict())
        for key, value in override.as_dict().items():
            if value not in (None, 0) or key == "max_core_size_bytes":
                setattr(merged, key, value)
        return merged

    def tighten(self, timeout: Optional[float]) -> "ResourceLimit":
        """Return a copy whose wall timeout is at most ``timeout`` seconds."""
        if timeout is None:
            return self
        current = self.wall_timeout or timeout
        clone = ResourceLimit(**self.as_dict())
        clone.wall_timeout = min(float(current), float(timeout))
        if clone.cpu_seconds:
            clone.cpu_seconds = min(clone.cpu_seconds, max(1, int(clone.wall_timeout)))
        return clone

    def as_dict(self) -> Dict[str, Any]:
        """Plain-dict view of the envelope."""
        return {
            "cpu_seconds": self.cpu_seconds,
            "memory_bytes": self.memory_bytes,
            "wall_timeout": self.wall_timeout,
            "max_processes": self.max_processes,
            "max_open_files": self.max_open_files,
            "max_file_size_bytes": self.max_file_size_bytes,
            "max_core_size_bytes": self.max_core_size_bytes,
            "cpu_shares": self.cpu_shares,
            "pids_limit": self.pids_limit,
        }

    def describe(self) -> str:
        """Compact human-readable summary used in logs."""
        parts = []
        if self.cpu_seconds:
            parts.append(f"cpu={self.cpu_seconds}s")
        if self.memory_bytes:
            parts.append(f"mem={format_size(self.memory_bytes)}")
        if self.wall_timeout:
            parts.append(f"wall={self.wall_timeout:g}s")
        if self.max_processes:
            parts.append(f"nproc={self.max_processes}")
        if self.pids_limit:
            parts.append(f"pids={self.pids_limit}")
        return ", ".join(parts) or "unrestricted"


@dataclass
class ResourceUsage:
    """Observed resource consumption for a finished execution."""

    wall_seconds: float = 0.0
    cpu_seconds: float = 0.0
    max_rss_bytes: int = 0
    exceeded: Dict[str, bool] = field(default_factory=dict)

    def as_dict(self) -> Dict[str, Any]:
        return {
            "wall_seconds": round(self.wall_seconds, 4),
            "cpu_seconds": round(self.cpu_seconds, 4),
            "max_rss_bytes": self.max_rss_bytes,
            "exceeded": {k: v for k, v in self.exceeded.items() if v},
        }


class ResourceLimiter:
    """
    Applies a :class:`ResourceLimit` to different execution backends.

    Example::

        limiter = ResourceLimiter(ResourceLimit.from_config("process"))
        proc = await asyncio.create_subprocess_shell(
            cmd, preexec_fn=limiter.preexec_fn(), ...
        )
        result = await limiter.run_with_timeout(proc.communicate())
    """

    def __init__(self, limit: Optional[ResourceLimit] = None, runtime: str = "process"):
        self.limit = limit or ResourceLimit.from_config(runtime)
        self.runtime = runtime

    # ------------------------------------------------------------------ #
    # process backend
    # ------------------------------------------------------------------ #

    def preexec_fn(self) -> Optional[Callable[[], None]]:
        """
        Build a ``preexec_fn`` that calls ``setrlimit`` in the forked child.

        Returns ``None`` on platforms without the ``resource`` module so callers
        can pass it straight to :func:`asyncio.create_subprocess_exec`.
        """
        if not HAS_RLIMIT:
            return None

        limit = self.limit

        def _apply() -> None:  # pragma: no cover - runs in the forked child
            _set_rlimit(_resource.RLIMIT_CORE, limit.max_core_size_bytes)
            if limit.cpu_seconds:
                _set_rlimit(_resource.RLIMIT_CPU, limit.cpu_seconds)
            if limit.memory_bytes:
                _set_rlimit(getattr(_resource, "RLIMIT_AS", _resource.RLIMIT_DATA), limit.memory_bytes)
            if limit.max_processes and hasattr(_resource, "RLIMIT_NPROC"):
                _set_rlimit(_resource.RLIMIT_NPROC, limit.max_processes)
            if limit.max_open_files:
                _set_rlimit(_resource.RLIMIT_NOFILE, limit.max_open_files)
            if limit.max_file_size_bytes:
                _set_rlimit(_resource.RLIMIT_FSIZE, limit.max_file_size_bytes)
            os.setsid()

        return _apply

    def ulimit_prefix(self) -> str:
        """
        Shell prefix that applies the limits via ``ulimit``.

        Used when the command must run through ``/bin/sh`` (for example inside a
        container) and ``preexec_fn`` is not reachable. Returns ``""`` on
        platforms where ``ulimit`` is unavailable.
        """
        if sys.platform.startswith("win"):
            return ""
        parts = []
        if self.limit.cpu_seconds:
            parts.append(f"ulimit -t {self.limit.cpu_seconds}")
        if self.limit.memory_bytes:
            parts.append(f"ulimit -v {self.limit.memory_bytes // 1024}")
        if self.limit.max_open_files:
            parts.append(f"ulimit -n {self.limit.max_open_files}")
        if self.limit.max_file_size_bytes:
            parts.append(f"ulimit -f {self.limit.max_file_size_bytes // 512}")
        parts.append("ulimit -c 0")
        return " && ".join(parts) + " && " if parts else ""

    # ------------------------------------------------------------------ #
    # docker backend
    # ------------------------------------------------------------------ #

    def docker_kwargs(self) -> Dict[str, Any]:
        """Translate the envelope into ``docker.containers.run`` keywords."""
        kwargs: Dict[str, Any] = {}
        if self.limit.memory_bytes:
            kwargs["mem_limit"] = format_size(self.limit.memory_bytes)
            kwargs["memswap_limit"] = format_size(self.limit.memory_bytes)
        if self.limit.cpu_shares:
            kwargs["nano_cpus"] = int(self.limit.cpu_shares * 1e9)
        if self.limit.pids_limit:
            kwargs["pids_limit"] = self.limit.pids_limit
        if self.limit.max_open_files:
            kwargs["ulimits"] = [{"Name": "nofile", "Soft": self.limit.max_open_files, "Hard": self.limit.max_open_files}]
        return kwargs

    # ------------------------------------------------------------------ #
    # timeout enforcement
    # ------------------------------------------------------------------ #

    @property
    def timeout(self) -> Optional[float]:
        """Effective wall-clock timeout in seconds."""
        return self.limit.wall_timeout

    async def run_with_timeout(self, awaitable: Any, timeout: Optional[float] = None) -> Any:
        """
        Await ``awaitable`` under the configured wall timeout.

        Raises :class:`~agentmesh.core.exceptions.SandboxError` on expiry.
        """
        effective = timeout if timeout is not None else self.limit.wall_timeout
        if not effective:
            return await awaitable
        try:
            return await asyncio.wait_for(awaitable, timeout=effective)
        except asyncio.TimeoutError as exc:
            raise SandboxError(f"Execution exceeded wall timeout of {effective:g}s") from exc

    def check(self, usage: ResourceUsage) -> ResourceUsage:
        """Annotate ``usage`` with which limits were breached."""
        usage.exceeded = {
            "wall": bool(self.limit.wall_timeout and usage.wall_seconds > self.limit.wall_timeout),
            "cpu": bool(self.limit.cpu_seconds and usage.cpu_seconds > self.limit.cpu_seconds),
            "memory": bool(self.limit.memory_bytes and usage.max_rss_bytes > self.limit.memory_bytes),
        }
        return usage

    def describe(self) -> Dict[str, Any]:
        """Full limiter description for ``/sandboxes`` API responses."""
        return {
            "runtime": self.runtime,
            "rlimit_supported": HAS_RLIMIT,
            "summary": self.limit.describe(),
            **self.limit.as_dict(),
        }


class ResourceMonitor:
    """
    Async context manager that measures wall/CPU time and peak RSS.

    Uses ``psutil`` when available for accurate per-process RSS; otherwise falls
    back to ``resource.getrusage`` deltas (POSIX) or wall time only (Windows).
    """

    def __init__(self, pid: Optional[int] = None, interval: float = 0.25):
        self.pid = pid
        self.interval = interval
        self.usage = ResourceUsage()
        self._start = 0.0
        self._task: Optional[asyncio.Task] = None
        self._proc: Any = None

    async def __aenter__(self) -> "ResourceMonitor":
        self._start = time.perf_counter()
        if self.pid is not None:
            try:
                import psutil

                self._proc = psutil.Process(self.pid)
                self._task = asyncio.create_task(self._sample())
            except Exception:
                self._proc = None
        return self

    async def __aexit__(self, exc_type, exc, tb) -> None:
        self.usage.wall_seconds = time.perf_counter() - self._start
        if self._task is not None:
            self._task.cancel()
            try:
                await self._task
            except (asyncio.CancelledError, Exception):
                pass
        if self._proc is None and HAS_RLIMIT:
            rusage = _resource.getrusage(_resource.RUSAGE_CHILDREN)
            self.usage.cpu_seconds = rusage.ru_utime + rusage.ru_stime
            # ru_maxrss is KiB on Linux, bytes on macOS.
            scale = 1 if sys.platform == "darwin" else 1024
            self.usage.max_rss_bytes = max(self.usage.max_rss_bytes, rusage.ru_maxrss * scale)

    async def _sample(self) -> None:
        while True:
            try:
                info = self._proc.memory_info()
                self.usage.max_rss_bytes = max(self.usage.max_rss_bytes, int(info.rss))
                times = self._proc.cpu_times()
                self.usage.cpu_seconds = float(times.user + times.system)
            except Exception:
                return
            await asyncio.sleep(self.interval)


__all__ = [
    "HAS_RLIMIT",
    "ResourceLimit",
    "ResourceLimiter",
    "ResourceMonitor",
    "ResourceUsage",
    "format_size",
    "parse_size",
]


def _set_rlimit(which: int, value: int) -> None:  # pragma: no cover - child process
    """Best-effort ``setrlimit`` that never raises into the fork."""
    if _resource is None:
        return
    try:
        soft, hard = _resource.getrlimit(which)
        ceiling = value if hard == _resource.RLIM_INFINITY else min(value, hard)
        _resource.setrlimit(which, (ceiling, hard))
    except (ValueError, OSError):
        pass
