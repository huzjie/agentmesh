#!/usr/bin/env python3
"""
Sandbox isolation example — run untrusted code inside an isolated sandbox.

AgentMesh provides a :class:`~agentmesh.sandbox.Sandbox` abstraction with two
ready-made backends:

* :class:`~agentmesh.sandbox.ProcessSandbox` — spawns the code as a subprocess
  in a throwaway workspace directory. Lightweight, needs no extra services, and
  is what we use here by default.
* :class:`~agentmesh.sandbox.DockerSandbox` — runs the code inside a container
  with CPU / memory / network limits. We demonstrate it too, falling back
  gracefully when Docker is not available on the host.

The example shows three things sandboxes are good for:

1. Running code that *should* succeed and capturing its output.
2. Enforcing a **time limit** — a runaway ``while True`` loop is killed.
3. Isolating the filesystem — files written inside the sandbox stay inside it.

Run it directly (no server required)::

    python examples/sandbox_isolation.py
"""

from __future__ import annotations

import asyncio
import sys
from pathlib import Path

_ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(_ROOT / "src"))

from agentmesh.core.models import SandboxType
from agentmesh.sandbox import DockerSandbox, ProcessSandbox, Sandbox, SandboxFactory


def _banner(title: str) -> None:
    print(f"\n{'=' * 68}\n{title}\n{'=' * 68}")


async def demonstrate(sandbox: Sandbox, label: str) -> None:
    _banner(f"{label}: {sandbox.sandbox_id}")
    await sandbox.start()
    print(f"  started   : {sandbox.is_running}")

    # 1) A normal command — stdout is captured.
    result = await sandbox.execute("python -c \"print(21 * 2)\"", timeout=30)
    print(f"  ok        : exit={result['exit_code']} success={result['success']}")
    print(f"             stdout={result['stdout'].strip()!r}")

    # 2) Filesystem isolation — write inside, read back, confirm it is scoped.
    await sandbox.write_file("/work/note.txt", "secret produced inside the sandbox")
    content = await sandbox.read_file("/work/note.txt")
    print(f"  file i/o  : wrote + read {content!r}")

    # 3) Resource limit — an infinite loop must be killed by the timeout.
    runaway = await sandbox.execute("python -c \"while True: pass\"", timeout=2)
    print(f"  timeout   : exit={runaway['exit_code']} success={runaway['success']}")
    print(f"             stderr={runaway['stderr'].strip()!r}")

    # 4) A failing command — non-zero exit is reported, not raised.
    bad = await sandbox.execute("python -c \"raise SystemExit('boom')\"", timeout=10)
    print(f"  failure   : exit={bad['exit_code']} success={bad['success']}")
    print(f"             stderr={bad['stderr'].strip()!r}")

    await sandbox.stop()
    print(f"  stopped   : {not sandbox.is_running}")


async def main() -> int:
    # Process sandbox: always available, ideal for trusted-ish local execution.
    await demonstrate(ProcessSandbox(), "ProcessSandbox")

    # Docker sandbox: only if the daemon is reachable. We try and degrade.
    _banner("DockerSandbox (optional)")
    try:
        await demonstrate(SandboxFactory.create(SandboxType.DOCKER), "DockerSandbox")
    except Exception as exc:  # docker not installed / daemon down / image missing
        print(f"  skipped   : Docker sandbox unavailable ({exc})")
        print("             install Docker and pull the configured image to enable it.")

    print("\nDone. Each sandbox cleaned up its own workspace directory.")
    return 0


if __name__ == "__main__":
    raise SystemExit(asyncio.run(main()))
