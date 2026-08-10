#!/usr/bin/env python3
"""
Cross-session handoff example — Agent A delegates a task to Agent B.

Real multi-agent systems rarely keep every agent in one process. Instead each
agent runs in its own *session* and talk over the message bus. This example
shows the two primitives the bus gives you:

* **TASK** — a normal request, sent with :meth:`AgentMeshClient.send_message`.
* **HANDOFF** — ``POST /api/v1/messages/handoff``: like a TASK, but carries a
  ``context_summary`` so the receiving agent inherits all the prior context
  without re-sending it. This is how one agent can pick up where another left
  off (e.g. "research finished, here is the summary, now you write it up").

We connect Agent B to ``WS /ws/{session}`` so it receives messages in real time,
then have Agent A send a TASK followed by a HANDOFF, and print everything B sees.

Run it against a live server::

    python -m agentmesh.api.server            # in one terminal
    python examples/cross_session_handoff.py  # in another

Or let the example connect to an already-running server with
``--base-url http://host:port``.
"""

from __future__ import annotations

import argparse
import asyncio
import sys
from typing import List

from agentmesh_sdk import (
    AgentBuilder,
    AgentMeshClient,
    AgentMeshError,
    AgentRole,
    ConnectionError as AgentMeshConnectionError,
    MessageThread,
    MessageType,
)


def _banner(title: str) -> None:
    print(f"\n{'=' * 68}\n{title}\n{'=' * 68}")


async def main() -> int:
    parser = argparse.ArgumentParser(description="AgentMesh cross-session handoff")
    parser.add_argument("--base-url", default=None, help="API base URL (env AGENTMESH_BASE_URL)")
    parser.add_argument("--api-key", default=None, help="API key (env AGENTMESH_API_KEY)")
    args = parser.parse_args()

    async with AgentMeshClient(args.base_url, api_key=args.api_key) as client:
        try:
            await client.health()
        except AgentMeshConnectionError as exc:
            print(f"\nCannot reach AgentMesh server: {exc}\n", file=sys.stderr)
            print("Start it with:  python -m agentmesh.api.server", file=sys.stderr)
            return 2

        # Two logical sessions; a "session" is just an address the bus can route to.
        session_a = "sess-handoff-a"   # Agent A (the delegator)
        session_b = "sess-handoff-b"   # Agent B (the specialist that receives work)

        _banner("Register the two agents (so the dashboard reflects them)")
        agent_a = (
            AgentBuilder("Triage").role(AgentRole.ORCHESTRATOR)
            .provider("openai").prompt("Classify incoming requests and delegate.")
            .build()
        )
        agent_b = (
            AgentBuilder("Specialist").role(AgentRole.WORKER)
            .provider("anthropic").prompt("Resolve the delegated task thoroughly.")
            .build()
        )
        for agent in (agent_a, agent_b):
            registered = await client.create_agent(agent)
            print(f"  {registered.name} -> {registered.agent_id}")

        thread = MessageThread(participants=[session_a, session_b])

        _banner("Agent B connects and listens on its session")
        stream = client.stream_messages(session_b, idle_timeout=6.0)
        received: List[str] = []

        async def listen() -> None:
            async for frame in stream:
                line = f"  [{frame.message_type.value}] from {frame.sender_id}: {frame.content}"
                received.append(line)
                print(line)
                if frame.message_type == MessageType.HANDOFF:
                    break  # handoff is the last thing we expect

        listener = asyncio.create_task(listen())
        await asyncio.sleep(0.4)  # let the WS handshake finish

        _banner("Agent A sends a TASK to Agent B")
        task_id = await client.send_message(
            to=session_b,
            content={"question": "Summarise the Q3 incident postmortems."},
            sender_id=session_a,
            message_type=MessageType.TASK,
            context_summary="Q3 reliability work",
        )
        print(f"  task_id   : {task_id}")

        _banner("Agent A hands off full context to Agent B")
        handoff_id = await client.handoff(
            from_session=session_a,
            to_session=session_b,
            content={
                "task": "Write the executive summary of the Q3 postmortems",
                "progress": "research complete, 3 root causes identified",
                "artifacts": ["postmortem-1.md", "postmortem-2.md"],
            },
            context_summary="Q3 had 3 SEV-2 incidents; themes: flaky deploys, missing alerts, runbook drift",
        )
        print(f"  handoff_id: {handoff_id}")

        try:
            await asyncio.wait_for(listener, timeout=10.0)
        except asyncio.TimeoutError:
            print("  (listener timed out waiting for a handoff frame)")

        _banner("Live session / peer view from the server")
        sessions = await client.list_sessions()
        print(f"  sessions  : {[s['session_id'] for s in sessions]}")
        peers = await client.list_peers(session_a)
        print(f"  peers of A: {[p['session_id'] for p in peers]}")

        _banner("Local conversation record")
        # Record the messages we sent for a clean transcript.
        thread.post(session_a, session_b, {"question": "Summarise the Q3 incident postmortems."},
                     message_type=MessageType.TASK, context_summary="Q3 reliability work")
        print(thread.transcript())

        _banner("Cleanup")
        for agent in (agent_a, agent_b):
            await client.delete_agent(agent.agent_id)
            print(f"  deleted {agent.name}")

        print(f"\nAgent B received {len(received)} frame(s) over the WebSocket.")
        return 0


if __name__ == "__main__":
    try:
        raise SystemExit(asyncio.run(main()))
    except AgentMeshError as exc:
        print(f"error: {exc}", file=sys.stderr)
        raise SystemExit(1) from exc
