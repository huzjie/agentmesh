#!/usr/bin/env python3
"""
AgentMesh Python SDK — end-to-end quick start.

Exercises every area of the SDK against a live API server:

1. health / readiness / metrics
2. agent CRUD with ``AgentBuilder``
3. tool discovery and execution
4. provider discovery
5. cross-session messaging + WebSocket drain
6. a sequential workflow built with ``WorkflowBuilder``
7. execution listing and audit trail

Run it::

    pip install -e sdk/python
    agentmesh serve                       # or: python -m agentmesh.api.server
    python sdk/python/examples/quickstart_sdk.py

Options::

    --base-url http://localhost:8000      # default, or $AGENTMESH_BASE_URL
    --api-key  dev-key                    # optional, or $AGENTMESH_API_KEY
"""

from __future__ import annotations

import argparse
import asyncio
import sys
from typing import List

from agentmesh_sdk import (
    Agent,
    AgentBuilder,
    AgentMeshClient,
    AgentMeshError,
    AgentRole,
    ConnectionError as AgentMeshConnectionError,
    MessageThread,
    MessageType,
    WorkflowBuilder,
    WorkflowTopology,
)


def section(title: str) -> None:
    print(f"\n{'=' * 68}\n{title}\n{'=' * 68}")


async def show_health(client: AgentMeshClient) -> None:
    section("1. Health & metrics")
    health = await client.health()
    print(f"  status      : {health['status']}")
    print(f"  version     : {health['version']}")
    print(f"  sessions    : {health['message_bus']}")

    ready = await client.ready()
    print(f"  ready       : {ready['ready']}  checks={ready['checks']}")

    metrics = await client.get_metrics()
    print(f"  agents      : {metrics['agentmesh_agents_registered']}")
    print(f"  workflows   : {metrics['agentmesh_workflows_active']}")
    print(f"  messages    : {metrics['agentmesh_messages_stored']}")


async def create_agents(client: AgentMeshClient) -> List[Agent]:
    section("2. Agents")

    planner = (
        AgentBuilder("Planner")
        .role(AgentRole.ORCHESTRATOR)
        .provider("openai", model="gpt-5.6-luna")
        .prompt("Break the request into an ordered list of concrete steps.")
        .sampling(temperature=0.2, max_tokens=1024)
        .permission("workflow:execute")
        .meta(stage="plan")
        .build()
    )

    researcher = (
        AgentBuilder("Researcher")
        .role(AgentRole.WORKER)
        .provider("qwen", model="qwen-max-2025-07-14")
        .prompt("Gather facts for each step and cite the source.")
        .tool("web_fetch", "Fetch content from a URL", {"type": "object", "properties": {"url": {"type": "string"}}})
        .permission("tool:execute")
        .meta(stage="research")
        .build()
    )

    writer = (
        AgentBuilder("Writer")
        .role(AgentRole.WORKER)
        .provider("anthropic", model="claude-sonnet-5")
        .prompt("Turn the findings into a tight executive summary.")
        .sampling(temperature=0.6)
        .meta(stage="write")
        .build()
    )

    created: List[Agent] = []
    for agent in (planner, researcher, writer):
        registered = await client.create_agent(agent)
        created.append(registered)
        print(f"  registered  {registered.agent_id}  {registered.name} ({registered.role.value})")

    print("\n  GET /api/v1/agents:")
    for summary in await client.list_agents():
        print(f"    {summary}")

    detail = await client.get_agent(created[1].agent_id)
    print(f"\n  GET /api/v1/agents/{detail.agent_id}:")
    print(f"    provider={detail.provider} model={detail.model} temperature={detail.temperature}")
    print(f"    tools={[t.name for t in detail.tools]} permissions={detail.permissions}")

    return created


async def use_tools(client: AgentMeshClient) -> None:
    section("3. Tools")
    tools = await client.list_tools()
    print(f"  {len(tools)} tools registered:")
    for tool in tools:
        print(f"    {tool['name']:<20} {tool['description']}")

    now = await client.execute_tool("get_current_time", {})
    print(f"\n  get_current_time -> {now}")

    parsed = await client.execute_tool("parse_json", {"json_string": '{"agents": 3, "ok": true}'})
    print(f"  parse_json       -> {parsed}")


async def show_providers(client: AgentMeshClient) -> None:
    section("4. Providers")
    providers = await client.list_providers()
    print(f"  configured: {providers or '(none - set provider API keys in config/default.yaml)'}")


async def exchange_messages(client: AgentMeshClient) -> None:
    section("5. Cross-session messaging")

    listener_session = "sess-quickstart-listener"
    sender_session = "sess-quickstart-sender"

    thread = MessageThread(participants=[sender_session, listener_session])
    outgoing = thread.post(
        sender_session,
        listener_session,
        {"task": "Summarise the AgentMesh SDK quickstart"},
        message_type=MessageType.TASK,
        context_summary="quickstart demo",
    )

    # The listener must be connected before the message is sent: the bus only
    # queues for sessions that are registered.
    stream = client.stream_messages(listener_session, idle_timeout=5.0)
    received = []

    async def listen() -> None:
        async for frame in stream:
            received.append(frame)
            break

    listener = asyncio.create_task(listen())
    await asyncio.sleep(0.4)  # let the WebSocket handshake complete

    message_id = await client.send_message(outgoing)
    print(f"  sent      {message_id} -> {listener_session}")

    handoff_id = await client.handoff(
        from_session=sender_session,
        to_session=listener_session,
        content={"task": "Take over the summary", "progress": 0.5},
        context_summary="Sender finished research, handing off the writing phase",
    )
    print(f"  handoff   {handoff_id} -> {listener_session}")

    await asyncio.wait_for(listener, timeout=8.0)
    for frame in received:
        print(f"  received  {frame}")

    remaining = await client.list_messages(listener_session, limit=5, timeout=2.0)
    print(f"  drained   {len(remaining)} further message(s) from the queue")
    for frame in remaining:
        print(f"            {frame}")

    print("\n  local thread transcript:")
    for line in thread.transcript().splitlines():
        print(f"  {line}")

    sessions = await client.list_sessions()
    print(f"\n  active sessions: {[s['session_id'] for s in sessions]}")


async def run_workflow(client: AgentMeshClient, agents: List[Agent]) -> None:
    section("6. Workflow")

    workflow = (
        WorkflowBuilder("SDK quickstart pipeline")
        .describe("Plan, research and summarise the AgentMesh SDK")
        .topology(WorkflowTopology.SEQUENTIAL)
        .chain(*agents)
        .timeout(60)
        .retries(1)
        .meta(source="quickstart_sdk.py")
        .build()
    )

    created = await client.create_workflow(workflow)
    print(f"  created   {created.workflow_id} ({created.topology.value})")
    print(f"  agents    {[a.name for a in created.agents]}")
    print(f"  edges     {created.edges}")

    run = await client.run_workflow(created)
    print(f"\n  execution {run.execution_id}")
    print(f"  status    {run.status.value}  duration={run.duration:.3f}s")

    if run.succeeded:
        for agent in created.agents:
            print(f"  {agent.name:<12} -> {run.result_for(agent)}")
    else:
        print(f"  errors    {run.errors}")
        print(
            "  note      no agent worker was attached to these sessions, so the\n"
            "            orchestrator had nobody to answer its TASK messages.\n"
            "            examples/multi_agent_research.py runs real workers."
        )

    executions = await client.list_workflows()
    print(f"\n  live executions: {len(executions)}")
    for execution in executions:
        print(f"    {execution}")


async def show_audit(client: AgentMeshClient) -> None:
    section("7. Audit trail")
    entries = await client.list_audit(limit=10)
    if not entries:
        print("  (auditing disabled)")
        return
    for entry in entries[-10:]:
        print(f"  {entry['timestamp']}  {entry['action']:<18} {entry['subject']:<8} {entry['resource']}")


async def cleanup(client: AgentMeshClient, agents: List[Agent]) -> None:
    section("8. Cleanup")
    for agent in agents:
        deleted = await client.delete_agent(agent.agent_id)
        print(f"  deleted {agent.agent_id} ({agent.name}): {deleted}")


async def main(argv: List[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="AgentMesh Python SDK quickstart")
    parser.add_argument("--base-url", default=None, help="API base URL (env AGENTMESH_BASE_URL)")
    parser.add_argument("--api-key", default=None, help="API key (env AGENTMESH_API_KEY)")
    args = parser.parse_args(argv)

    async with AgentMeshClient(args.base_url, api_key=args.api_key) as client:
        print(f"AgentMesh SDK quickstart -> {client.base_url}")
        try:
            await show_health(client)
        except AgentMeshConnectionError as exc:
            print(f"\n{exc}\n", file=sys.stderr)
            return 2

        agents = await create_agents(client)
        await use_tools(client)
        await show_providers(client)
        await exchange_messages(client)
        await run_workflow(client, agents)
        await show_audit(client)
        await cleanup(client, agents)

    print("\nDone.")
    return 0


if __name__ == "__main__":
    try:
        raise SystemExit(asyncio.run(main()))
    except AgentMeshError as error:
        print(f"error: {error}", file=sys.stderr)
        raise SystemExit(1) from error
