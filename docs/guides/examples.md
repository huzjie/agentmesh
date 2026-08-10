# Examples

Runnable scripts live in [`examples/`](../../examples). They are ordinary Python
files — no test runner, no fixtures. Each one is self-contained and prints its
progress to stdout.

| Script | Layer | Requires a running server? | Requires LLM keys? |
| --- | --- | --- | --- |
| [`quickstart.py`](../../examples/quickstart.py) | In-process library (`agentmesh.*`) | No | No (for the messaging half) |
| [`sdk_usage.py`](../../examples/sdk_usage.py) | HTTP client (`agentmesh_sdk`) | Yes — `agentmesh serve` | No |

---

## Setup

Both scripts assume the package is importable. From the repository root:

```bash
python -m venv .venv
source .venv/bin/activate        # Windows: .venv\Scripts\activate
pip install -e .
```

`sdk_usage.py` additionally needs the SDK:

```bash
pip install -e ./sdk/python
```

---

## `quickstart.py` — orchestrator and message bus, in-process

Run it directly; nothing else needs to be up:

```bash
python examples/quickstart.py
```

### What it demonstrates

1. **Bootstrapping the bus.** `await init_message_bus()` returns the process-wide
   `MessageBus` singleton. With no Redis reachable it silently falls back to the
   in-memory backend, which is why the script runs on a bare machine.
2. **Declaring agents.** Three `AgentConfig` objects — a `WORKER` researcher on
   `openai`, a `WORKER` writer on `anthropic`, and a `REVIEWER`. `agent_id` is
   auto-generated (`agent-<uuid>`), so the script never hardcodes IDs.
3. **Registering with the orchestrator.** `orchestrator.register_agent(cfg)`
   populates `_agent_registry`, which is what `/metrics` reports as
   `agentmesh_agents_registered`.
4. **Defining and running a workflow.** A `WorkflowDefinition` with
   `topology=WorkflowTopology.SEQUENTIAL` is passed to `orchestrator.execute()`.
   The returned `WorkflowExecution` carries `status`, `execution_id`, and
   `results`.
5. **Cross-session handoff.** Two `SessionInfo` objects are registered on the
   bus, `bus.list_agents(session_a.session_id)` performs peer discovery, and
   `bus.handoff(...)` sends a `MessageType.HANDOFF` message at
   `MessagePriority.HIGH` with a `context_summary`.
6. **Teardown.** `unregister_session()` for each session, then `bus.stop()`.

### Expected output shape

```text
Message bus started

Executing workflow: Content Creation Pipeline
Topology: sequential
Agents: ['Researcher', 'Writer', 'Reviewer']

Workflow Status: completed
Results: {...}

--- Cross-Session Handoff Demo ---
Session A peers: 1 reachable
Handoff sent: msg-3f1c...

Done!
```

### Notes

- **Without provider credentials** the workflow still completes its control
  flow; only the LLM call results are empty or stubbed. Export `OPENAI_API_KEY`
  and `ANTHROPIC_API_KEY` to get real completions.
- `list_agents` returns *other* reachable sessions, so session A sees exactly
  one peer (session B) — not two.
- The script does **not** start the HTTP API. It exercises
  `agentmesh.orchestrator` and `agentmesh.message_bus` directly, which makes it
  the fastest way to debug topology behaviour.

### Adapting it

Swap the topology in one line to compare execution semantics:

```python
workflow = WorkflowDefinition(
    name="Fan-out",
    topology=WorkflowTopology.PARALLEL,   # sequential | parallel | dag | router | swarm
    agents=[researcher, writer, reviewer],
)
```

For `DAG`, populate `WorkflowDefinition.edges`; for `ROUTER`, the first agent
acts as the dispatcher. See [Workflows](workflows.md) for the full contract of
each topology.

---

## `sdk_usage.py` — driving the REST API

Start the server in one terminal:

```bash
agentmesh serve
# or: python -m agentmesh.api.server
```

Then run:

```bash
python examples/sdk_usage.py
```

### What it demonstrates

1. **Async context manager.** `async with AgentMeshClient(base_url=...) as
   client:` opens and closes the underlying `httpx.AsyncClient`.
2. **Health probe.** `await client.health()` → `GET /health`, returning
   `status` and `version`.
3. **Creating agents in a loop.** `client.agents.create(name=..., role=...)` →
   `POST /api/v1/agents`. Roles are the lowercase enum values (`worker`,
   `reviewer`, `orchestrator`, `observer`).
4. **Listing agents.** `client.agents.list()` → `GET /api/v1/agents`, whose
   payload contains `agents` and `total`.
5. **Tools and providers.** `client.tools.list()`, `client.providers.list()`,
   and `client.tools.execute("get_current_time", {})`.

### Known gap in this example

> [!IMPORTANT]
> As shipped, `AgentMeshClient` only wires the **`agents`** sub-API. The
> `tools` and `providers` attributes used in the second half of
> `sdk_usage.py` are **not attached to the client**, so the script raises
> `AttributeError: 'AgentMeshClient' object has no attribute 'tools'` once it
> reaches the tools section.

The `ToolsAPI` / `ProvidersAPI` / `SessionsAPI` / `WorkflowsAPI` /
`MessagesAPI` classes all exist in
[`sdk/python/agentmesh_sdk/__init__.py`](../../sdk/python/agentmesh_sdk/__init__.py);
they are simply never assigned in `AgentMeshClient.__init__`. Two ways forward:

**Option A — attach them yourself** (the `Mesh` wrapper pattern documented in
[Python SDK](sdk-python.md#filling-the-gap-the-mesh-wrapper)):

```python
from agentmesh_sdk import AgentMeshClient, ToolsAPI, ProvidersAPI

async with AgentMeshClient(base_url="http://localhost:8000") as client:
    client.tools = ToolsAPI(client)
    client.providers = ProvidersAPI(client)
    tools = await client.tools.list()
```

**Option B — call the endpoints directly** using the client's request helper:

```python
tools = await client._request("GET", "/api/v1/tools")
```

Wiring these sub-APIs into `AgentMeshClient` is tracked on the
[roadmap](../roadmap.md#sdk).

### Expected output shape

```text
Server: healthy v1.0.0

Creating agents...
  Created: agent-1a2b3c (Analyzer)
  Created: agent-4d5e6f (Builder)
  Created: agent-7g8h9i (Tester)

Total agents: 3
```

…followed by the `AttributeError` described above unless you apply Option A or B.

---

## Writing your own example

Keep new scripts consistent with the two above:

- Module docstring stating what is demonstrated and any prerequisites.
- `async def main()` plus `if __name__ == "__main__": asyncio.run(main())`.
- Print human-readable progress lines rather than logging configuration.
- Always tear down: `unregister_session()` then `bus.stop()`, or use the
  client's `async with`.
- Never hardcode `agent_id` / `session_id` / `execution_id` — read them back
  from the objects the API returns.

Minimal skeleton:

```python
"""Example: <one line>.

Prerequisites:
    1. <...>
"""

import asyncio

from agentmesh.message_bus import init_message_bus


async def main() -> None:
    bus = await init_message_bus()
    try:
        ...
    finally:
        await bus.stop()


if __name__ == "__main__":
    asyncio.run(main())
```

---

## Related

- [Quickstart](quickstart.md) — the five-minute path
- [Workflows](workflows.md) — semantics of all five topologies
- [Cross-session messaging](cross-session.md) — handoff and query protocols
- [Python SDK](sdk-python.md) — full client reference
- [CLI](cli.md) — the same operations from a terminal
