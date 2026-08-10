"""
AgentMesh Tests — Unit tests for core modules.
"""

import asyncio
import pytest
from agentmesh.core.models import (
    AgentConfig,
    AgentRole,
    AgentMessage,
    MessageType,
    WorkflowDefinition,
    WorkflowTopology,
)
from agentmesh.core.exceptions import (
    AgentMeshError,
    AgentNotFoundError,
    WorkflowError,
    SandboxError,
    MessageBusError,
    AuthenticationError,
    RateLimitError,
)
from agentmesh.sandbox import ProcessSandbox, SandboxFactory, SandboxType


class TestCoreModels:
    """Test core data models."""

    def test_agent_config_defaults(self):
        agent = AgentConfig(name="test-agent")
        assert agent.name == "test-agent"
        assert agent.role == AgentRole.WORKER
        assert agent.agent_id.startswith("agent-")
        assert len(agent.agent_id) > 20

    def test_agent_config_custom(self):
        agent = AgentConfig(
            name="custom-agent",
            role=AgentRole.ORCHESTRATOR,
            provider="anthropic",
            model="claude-sonnet-5",
            temperature=0.3,
        )
        assert agent.role == AgentRole.ORCHESTRATOR
        assert agent.provider == "anthropic"
        assert agent.model == "claude-sonnet-5"
        assert agent.temperature == 0.3

    def test_agent_message_creation(self):
        msg = AgentMessage(
            message_type=MessageType.TASK,
            sender_id="agent-1",
            receiver_id="agent-2",
            content={"task": "test"},
        )
        assert msg.message_type == MessageType.TASK
        assert msg.message_id.startswith("msg-")
        assert msg.sender_id == "agent-1"

    def test_workflow_definition(self):
        agents = [
            AgentConfig(name="a1"),
            AgentConfig(name="a2"),
            AgentConfig(name="a3"),
        ]
        wf = WorkflowDefinition(
            name="test-workflow",
            topology=WorkflowTopology.PARALLEL,
            agents=agents,
        )
        assert wf.topology == WorkflowTopology.PARALLEL
        assert len(wf.agents) == 3
        assert wf.workflow_id.startswith("wf-")

    def test_agent_role_enum(self):
        assert AgentRole.ORCHESTRATOR.value == "orchestrator"
        assert AgentRole.WORKER.value == "worker"
        assert AgentRole.REVIEWER.value == "reviewer"
        assert AgentRole.OBSERVER.value == "observer"

    def test_workflow_topology_enum(self):
        assert WorkflowTopology.SEQUENTIAL.value == "sequential"
        assert WorkflowTopology.PARALLEL.value == "parallel"
        assert WorkflowTopology.DAG.value == "dag"
        assert WorkflowTopology.ROUTER.value == "router"
        assert WorkflowTopology.SWARM.value == "swarm"


class TestExceptions:
    """Test exception hierarchy."""

    def test_base_exception(self):
        err = AgentMeshError("test error", code="TEST_ERROR")
        assert err.message == "test error"
        assert err.code == "TEST_ERROR"
        assert str(err) == "test error"

    def test_agent_not_found(self):
        err = AgentNotFoundError("agent-123")
        assert "agent-123" in str(err)
        assert err.code == "AGENT_NOT_FOUND"

    def test_workflow_error(self):
        err = WorkflowError("workflow failed", workflow_id="wf-123")
        assert err.code == "WORKFLOW_ERROR"
        assert err.details["workflow_id"] == "wf-123"

    def test_sandbox_error(self):
        err = SandboxError("sandbox crashed", sandbox_id="sb-123")
        assert err.code == "SANDBOX_ERROR"
        assert err.details["sandbox_id"] == "sb-123"

    def test_rate_limit_error(self):
        err = RateLimitError(retry_after=30)
        assert err.code == "RATE_LIMIT_ERROR"
        assert err.details["retry_after"] == 30


class TestSandbox:
    """Test sandbox implementations."""

    @pytest.mark.asyncio
    async def test_process_sandbox_lifecycle(self):
        sandbox = ProcessSandbox()
        await sandbox.start()
        assert sandbox.is_running

        await sandbox.stop()
        assert not sandbox.is_running

    @pytest.mark.asyncio
    async def test_process_sandbox_execute(self):
        sandbox = ProcessSandbox()
        await sandbox.start()

        result = await sandbox.execute("echo hello")
        assert result["success"]
        assert "hello" in result["stdout"]

        await sandbox.stop()

    @pytest.mark.asyncio
    async def test_process_sandbox_write_read(self):
        sandbox = ProcessSandbox()
        await sandbox.start()

        await sandbox.write_file("test.txt", "Hello AgentMesh!")
        content = await sandbox.read_file("test.txt")
        assert content == "Hello AgentMesh!"

        await sandbox.stop()

    @pytest.mark.asyncio
    async def test_sandbox_factory(self):
        sandbox = SandboxFactory.create(SandboxType.PROCESS)
        assert isinstance(sandbox, ProcessSandbox)

    def test_sandbox_factory_unknown_type(self):
        with pytest.raises(SandboxError):
            SandboxFactory.create("unknown_type")


class TestMessageBus:
    """Test message bus functionality."""

    @pytest.mark.asyncio
    async def test_message_bus_start_stop(self):
        from agentmesh.message_bus import MessageBus
        bus = MessageBus(backend="memory")
        await bus.start()
        assert bus._running
        await bus.stop()
        assert not bus._running

    @pytest.mark.asyncio
    async def test_send_receive_message(self):
        from agentmesh.message_bus import MessageBus
        from agentmesh.core.models import SessionInfo

        bus = MessageBus(backend="memory")
        await bus.start()

        # Register a session
        session = SessionInfo(agent_id="test-agent")
        await bus.register_session(session)

        # Send message
        msg = AgentMessage(
            message_type=MessageType.TASK,
            sender_id="orchestrator",
            receiver_id="test-agent",
            content="Hello",
        )
        await bus.send(msg)

        # Receive message
        received = await bus.receive(session.session_id, timeout=5.0)
        assert received is not None
        assert received.content == "Hello"

        await bus.unregister_session(session.session_id)
        await bus.stop()

    @pytest.mark.asyncio
    async def test_list_agents(self):
        from agentmesh.message_bus import MessageBus
        from agentmesh.core.models import SessionInfo

        bus = MessageBus(backend="memory")
        await bus.start()

        s1 = SessionInfo(agent_id="agent-1")
        s2 = SessionInfo(agent_id="agent-2")
        await bus.register_session(s1)
        await bus.register_session(s2)

        peers = await bus.list_agents(s1.session_id)
        assert len(peers) == 1
        assert peers[0].agent_id == "agent-2"

        await bus.unregister_session(s1.session_id)
        await bus.unregister_session(s2.session_id)
        await bus.stop()
