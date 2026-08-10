"""
AgentMesh Quick Start Example — Create agents and run a sequential workflow.

This example demonstrates:
1. Creating worker agents with different roles
2. Defining a sequential workflow
3. Executing the workflow
4. Using cross-session messaging (handoff)
"""

import asyncio
from agentmesh.core.models import (
    AgentConfig,
    AgentRole,
    WorkflowDefinition,
    WorkflowTopology,
)
from agentmesh.orchestrator import WorkflowOrchestrator
from agentmesh.message_bus import MessageBus, init_message_bus


async def main():
    # Initialize message bus
    bus = await init_message_bus()
    print("Message bus started")

    # Create orchestrator
    orchestrator = WorkflowOrchestrator(bus)

    # Define agents
    researcher = AgentConfig(
        name="Researcher",
        role=AgentRole.WORKER,
        provider="openai",
        model="gpt-5.6-luna",
        system_prompt="You are a research agent. Analyze topics and provide insights.",
    )

    writer = AgentConfig(
        name="Writer",
        role=AgentRole.WORKER,
        provider="anthropic",
        model="claude-sonnet-5",
        system_prompt="You are a writing agent. Create well-structured content.",
    )

    reviewer = AgentConfig(
        name="Reviewer",
        role=AgentRole.REVIEWER,
        provider="openai",
        model="gpt-5.6-luna",
        system_prompt="You are a review agent. Check quality and provide feedback.",
    )

    # Register agents
    orchestrator.register_agent(researcher)
    orchestrator.register_agent(writer)
    orchestrator.register_agent(reviewer)

    # Define workflow
    workflow = WorkflowDefinition(
        name="Content Creation Pipeline",
        description="Research a topic, write content, and review it",
        topology=WorkflowTopology.SEQUENTIAL,
        agents=[researcher, writer, reviewer],
    )

    print(f"\nExecuting workflow: {workflow.name}")
    print(f"Topology: {workflow.topology.value}")
    print(f"Agents: {[a.name for a in workflow.agents]}")

    # Execute workflow
    result = await orchestrator.execute(workflow)

    print(f"\nWorkflow Status: {result.status.value}")
    print(f"Results: {result.results}")

    # Demonstrate cross-session handoff
    print("\n--- Cross-Session Handoff Demo ---")

    # Register two sessions
    from agentmesh.core.models import SessionInfo, AgentMessage, MessageType
    session_a = SessionInfo(agent_id="agent-a", workflow_execution_id=result.execution_id)
    session_b = SessionInfo(agent_id="agent-b", workflow_execution_id=result.execution_id)

    await bus.register_session(session_a)
    await bus.register_session(session_b)

    # List peers (ListAgents pattern)
    peers = await bus.list_agents(session_a.session_id)
    print(f"Session A peers: {len(peers)} reachable")

    # Handoff from A to B
    handoff_msg = await bus.handoff(
        session_a.session_id,
        session_b.session_id,
        content={"task": "Continue analysis"},
        context_summary="Research completed, handoff for writing phase",
    )
    print(f"Handoff sent: {handoff_msg.message_id}")

    # Cleanup
    await bus.unregister_session(session_a.session_id)
    await bus.unregister_session(session_b.session_id)
    await bus.stop()
    print("\nDone!")


if __name__ == "__main__":
    asyncio.run(main())
