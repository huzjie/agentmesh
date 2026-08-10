"""
AgentMesh Tests — End-to-end CLI tests.

Drive the shipped entry point ``python -m agentmesh.cli`` as a subprocess and
assert it exits cleanly. The CLI imports are all lazy and the subprocess runs
with ``src/`` on ``PYTHONPATH`` so the package does not need to be installed.
"""

from __future__ import annotations

import os
import subprocess
import sys
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parents[2]
SRC_DIR = PROJECT_ROOT / "src"


def _run_cli(*args: str, cwd: Path | None = None) -> subprocess.CompletedProcess:
    env = dict(os.environ)
    existing = env.get("PYTHONPATH")
    env["PYTHONPATH"] = str(SRC_DIR) + (os.pathsep + existing if existing else "")
    return subprocess.run(
        [sys.executable, "-m", "agentmesh.cli", *args],
        capture_output=True,
        text=True,
        env=env,
        cwd=str(cwd) if cwd else None,
        timeout=60,
    )


class TestCliHelp:
    def test_cli_help_exits_zero(self):
        result = _run_cli("--help")
        assert result.returncode == 0
        assert "Usage" in result.stdout or "Usage" in result.stderr


class TestCliSmoke:
    def test_config_smoke(self):
        result = _run_cli("config")
        assert result.returncode == 0
        assert "AgentMesh" in (result.stdout + result.stderr)

    def test_peers_list_smoke(self):
        result = _run_cli("peers", "list")
        assert result.returncode == 0
        assert "Discovering peer agents" in result.stdout

    def test_init_project_smoke(self, tmp_path):
        target = tmp_path / "new-project"
        result = _run_cli("init", "--path", str(target))
        assert result.returncode == 0
        for directory in ("agents", "workflows", "tools", "config"):
            assert (target / directory).is_dir()
