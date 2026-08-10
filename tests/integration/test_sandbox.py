"""
AgentMesh Tests — Sandbox integration tests.

Exercise the real :class:`DockerSandbox` code paths:
- allowed code executes,
- a blocked filesystem op is rejected,
- resource limits are enforced at container-creation time.

When a Docker daemon is unavailable the tests drive the sandbox through a
fake ``docker`` SDK module (see ``conftest.fake_docker``) so the production
code in ``agentmesh.sandbox.docker_sandbox`` still runs. A live-Docker test
is additionally included and skips automatically when no daemon is present.
"""

from __future__ import annotations

import pytest

from agentmesh.core.exceptions import SandboxError
from agentmesh.sandbox import DockerSandbox, is_docker_available
from agentmesh.sandbox.docker_sandbox import WORKSPACE_MOUNT
from agentmesh.sandbox.resource_limiter import ResourceLimit


class TestDockerSandbox:
    @pytest.mark.asyncio
    async def test_allowed_code_executes(self, fake_docker, default_config):
        sandbox = DockerSandbox()
        await sandbox.start()
        assert sandbox.is_running

        result = await sandbox.execute("echo hello")
        assert result["success"] is True
        assert result["exit_code"] == 0
        # Demuxed (stdout, stderr) tuple from the fake container.
        assert "fake stdout" in result["stdout"]

        await sandbox.stop()
        assert not sandbox.is_running

    @pytest.mark.asyncio
    async def test_execute_script_writes_then_runs(self, fake_docker, default_config):
        sandbox = DockerSandbox()
        await sandbox.start()

        # execute_script writes into the workspace and runs it via exec_run.
        result = await sandbox.execute_script("print('hi from script')", interpreter="python3")
        assert result["success"] is True
        files = await sandbox.list_files()
        assert any(name.endswith(".txt") for name in files)

        await sandbox.stop()

    @pytest.mark.asyncio
    async def test_blocked_filesystem_op_rejected(self, fake_docker, default_config):
        sandbox = DockerSandbox()
        await sandbox.start()

        # A path that escapes the workspace must be refused, not written.
        with pytest.raises(SandboxError, match="escapes sandbox workspace"):
            await sandbox.write_file("../escape.txt", "should not be written")

        # Reading a missing file also raises SandboxError.
        with pytest.raises(SandboxError, match="not found"):
            await sandbox.read_file("does-not-exist.txt")

        await sandbox.stop()

    @pytest.mark.asyncio
    async def test_resource_limits_enforced(self, fake_docker, default_config):
        sandbox = DockerSandbox()
        await sandbox.start()

        # The container must be created with the configured CPU/memory caps
        # plus the security hardening flags.
        image, kwargs = fake_docker.containers.run_calls[0]
        assert image == default_config.sandbox.docker.image
        assert kwargs["mem_limit"] == default_config.sandbox.docker.memory_limit
        assert kwargs["nano_cpus"] == int(default_config.sandbox.docker.cpu_limit * 1e9)
        assert kwargs["cap_drop"] == ["ALL"]
        assert kwargs["security_opt"] == ["no-new-privileges:true"]
        assert kwargs["read_only"] is True
        assert kwargs["working_dir"] == WORKSPACE_MOUNT

        # A command killed by the OOM killer (exit 137) is reported as failure.
        container = fake_docker.containers.get(sandbox.container_id)
        container.exec_result.exit_code = 137
        container.exec_result.output = (b"", b"Killed")

        result = await sandbox.execute("python3 -c 'x = bytearray(10**9)'")
        assert result["success"] is False
        assert result["exit_code"] == 137

        await sandbox.stop()

    @pytest.mark.asyncio
    async def test_custom_resource_limit_object(self, fake_docker, default_config):
        limit = ResourceLimit(memory_bytes=64 * 1024 * 1024, cpu_shares=0.5, pids_limit=8)
        sandbox = DockerSandbox(limit=limit)
        await sandbox.start()

        image, kwargs = fake_docker.containers.run_calls[0]
        assert kwargs["mem_limit"] == "64m"
        assert kwargs["pids_limit"] == 8
        assert kwargs["nano_cpus"] == 500_000_000

        await sandbox.stop()

    @pytest.mark.asyncio
    async def test_stop_cleans_up(self, fake_docker, default_config):
        sandbox = DockerSandbox()
        await sandbox.start()
        container_id = sandbox.container_id
        assert container_id

        await sandbox.stop()
        assert sandbox.workspace is None or not sandbox.workspace.exists()
        assert sandbox.container_id is None


class TestDockerUnavailable:
    @pytest.mark.asyncio
    async def test_start_raises_when_daemon_unavailable(self, default_config):
        if is_docker_available():
            pytest.skip("Docker daemon is reachable; the unavailable-path test is moot")

        sandbox = DockerSandbox()
        with pytest.raises(SandboxError):
            await sandbox.start()

    @pytest.mark.asyncio
    async def test_execute_before_start_raises(self, fake_docker, default_config):
        sandbox = DockerSandbox()
        with pytest.raises(SandboxError, match="not started"):
            await sandbox.execute("echo nope")


class TestLiveDocker:
    @pytest.mark.asyncio
    async def test_real_container_executes(self, default_config):
        """Runs against a real Docker daemon when one is reachable."""
        if not is_docker_available():
            pytest.skip("Docker daemon not available")

        sandbox = DockerSandbox(image="alpine", read_only_rootfs=False)
        try:
            await sandbox.start()
        except SandboxError as exc:
            pytest.skip(f"Could not start a real container (image pull?): {exc}")

        try:
            result = await sandbox.execute("echo from-a-real-container")
            assert result["success"] is True
            assert "from-a-real-container" in result["stdout"]
        finally:
            await sandbox.stop()
