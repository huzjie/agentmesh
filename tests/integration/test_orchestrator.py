"""
AgentMesh Tests — Orchestrator integration tests.

Full loop: build two agents, wire them into a sequential workflow, execute
it on the in-memory message bus, and assert the completed execution state.
"""

from __future__ import annotations

import pytest

from agentmesh.core.models import (
    AgentConfig,
    AgentRole,
    WorkflowDefinition,
    WorkflowStatus,
    WorkflowTopology,
)


@pytest.fixture
def preserve_queues(memory_bus):
    """
    Keep a session's existing queue across ``register_session`` calls.

    ``WorkflowOrchestrator.execute`` re-registers every agent session when the
    workflow starts, and ``MessageBus.register_session`` replaces the mailbox
    queue — which would discard results pre-loaded via ``stub_agent_inbox``.
    This seam restores the pre-existing queue so the orchestrator's real
    send/receive flow sees the canned result (FIFO) after its own TASK.
    """

    original = memory_bus.register_session

    async def _register(session):
        had_queue = session.session_id in memory_bus._message_queues
        saved = memory_bus._message_queues.get(session.session_id)
        await original(session)
        if had_queue and saved is not None:
            memory_bus._message_queues[session.session_id] = saved

    memory_bus.register_session = _register  # type: ignore[method-assign]
    return memory_bus


class TestSequentialWorkflow:
    @pytest.mark.asyncio
    async def test_full_loop_two_agents(self, preserve_queues, orchestrator, stub_agent_inbox):
        """Two workers with pre-loaded results flow through a sequential run."""
        researcher = AgentConfig(name="Researcher", role=AgentRole.WORKER, provider="mock")
        writer = AgentConfig(name="Writer", role=AgentRole.WORKER, provider="mock")

        # Each worker's inbox already holds its canned RESULT, keyed by agent_id.
        await stub_agent_inbox(preserve_queues, researcher, {"findings": ["topic-a", "topic-b"]})
        await stub_agent_inbox(preserve_queues, writer, {"article": "draft article"})

        workflow = WorkflowDefinition(
            name="content-pipeline",
            description="Research then write",
            topology=WorkflowTopology.SEQUENTIAL,
            agents=[researcher, writer],
        )

        execution = await orchestrator.execute(workflow)

        assert execution.status == WorkflowStatus.COMPLETED
        assert execution.errors == []
        assert execution.workflow_id == workflow.workflow_id
        assert execution.total_steps == 2
        assert execution.current_step == 2
        assert execution.results[researcher.agent_id] == {
            "findings": ["topic-a", "topic-b"]
        }
        assert execution.results[writer.agent_id] == {"article": "draft article"}

    @pytest.mark.asyncio
    async def test_sequential_passes_previous_output(self, preserve_queues, orchestrator, stub_agent_inbox, send_spy):
        """The second step receives the first step's output as previous_output."""
        planner = AgentConfig(name="Planner", role=AgentRole.WORKER, provider="mock")
        executor = AgentConfig(name="Executor", role=AgentRole.WORKER, provider="mock")

        await stub_agent_inbox(preserve_queues, planner, {"plan": "step-1 done"})
        await stub_agent_inbox(preserve_queues, executor, {"executed": True})

        recorded = send_spy(preserve_queues)

        workflow = WorkflowDefinition(
            name="plan-execute",
            topology=WorkflowTopology.SEQUENTIAL,
            agents=[planner, executor],
        )
        execution = await orchestrator.execute(workflow)

        assert execution.status == WorkflowStatus.COMPLETED
        # Orchestrator sends: task to planner, task to executor.
        task_to_executor = next(
            m for m in recorded if m.receiver_id == executor.agent_id and m.message_type.value == "task"
        )
        assert task_to_executor.content["previous_output"] == {"plan": "step-1 done"}
        assert task_to_executor.content["step"] == 2


class TestWorkflowFailures:
    @pytest.mark.asyncio
    async def test_malformed_dag_edges_fail(self, memory_bus, orchestrator):
        """Edges referencing agents outside the workflow make the DAG run fail."""
        agent = AgentConfig(name="Only", role=AgentRole.WORKER, provider="mock")
        workflow = WorkflowDefinition(
            name="broken-dag",
            topology=WorkflowTopology.DAG,
            agents=[agent],
            edges=[{"from": "agent-ghost", "to": "agent-also-ghost"}],
        )

        execution = await orchestrator.execute(workflow)

        assert execution.status == WorkflowStatus.FAILED
        assert execution.results == {}
        assert execution.errors  # the KeyError from the unknown edge target

    @pytest.mark.asyncio
    async def test_unknown_topology_fails(self, memory_bus, orchestrator):
        workflow = WorkflowDefinition(
            name="impossible",
            agents=[AgentConfig(name="a", provider="mock")],
        )
        workflow.topology = "quantum"  # type: ignore[assignment]  # bypass pydantic enum validation

        execution = await orchestrator.execute(workflow)

        assert execution.status == WorkflowStatus.FAILED
        assert any("Unknown topology" in error for error in execution.errors)
