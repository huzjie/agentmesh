# Python SDK Guide

The official async Python client for the AgentMesh REST API. Source: [`sdk/python/agentmesh_sdk/`](../../sdk/python/agentmesh_sdk/).

## Installation

From the repository:

```bash
pip install -e sdk/python
```

From PyPI (once published):

```bash
pip install agentmesh-sdk
```

The only runtime dependency is `httpx>=0.27`. Python 3.11+ is required.

Verify:

```bash
python -c "from agentmesh_sdk import AgentMeshClient; print('ok')"
```

## Client basics

```python
import asyncio

from agentmesh_sdk import AgentMeshClient


async def main() -> None:
    async with AgentMeshClient(base_url="http://localhost:8000") as client:
        health = await client.health()
        print(health)
        # {'status': 'healthy', 'version': '1.0.0',
        #  'timestamp': '2026-08-10T09:14:22.481203', 'message_bus': 0}


asyncio.run(main())
```

| Parameter | Default | Purpose |
|-----------|---------|---------|
| `base_url` | `http://localhost:8000` | Trailing slashes are stripped |
| `api_key` | `None` | Sent as the `X-API-Key` header |
| `timeout` | `60.0` | Applied to connect, read, write and pool |

Without `async with`, close explicitly:

```python
client = AgentMeshClient()
try:
    ...
finally:
    await client.close()
```

### Wiring the sub-APIs

`AgentMeshClient` exposes `health()` and `.agents` directly. The other resource classes exist in the same module but are not attached yet, so construct them against the client's transport:

```python
from agentmesh_sdk import (
    AgentMeshClient,
    MessagesAPI,
    ProvidersAPI,
    SessionsAPI,
    ToolsAPI,
    WorkflowsAPI,
)


class Mesh:
    """Convenience wrapper exposing every resource group."""

    def __init__(self, base_url: str = "http://localhost:8000", api_key: str | None = None):
        self.client = AgentMeshClient(base_url=base_url, api_key=api_key)
        http = self.client._client
        self.agents = self.client.agents
        self.sessions = SessionsAPI(http)
        self.workflows = WorkflowsAPI(http)
        self.messages = MessagesAPI(http)
        self.providers = ProvidersAPI(http)
        self.tools = ToolsAPI(http)

    async def health(self):
        return await self.client.health()

    async def __aenter__(self):
        return self

    async def __aexit__(self, *exc):
        await self.client.close()
```

Every example below uses this `Mesh` wrapper where a non-agent resource is needed.

## Agents

```python
async with AgentMeshClient() as client:
    # Create
    agent = await client.agents.create(
        name="Researcher",
        role="worker",                  # orchestrator | worker | reviewer | observer
        provider="openai",
        model="gpt-5.6-luna",
        system_prompt="You research topics and return structured findings.",
        temperature=0.3,                # extra kwargs are merged into the body
        max_tokens=8192,
        permissions=["tool:execute", "message:send"],
    )
    print(agent)
    # {'agent_id': 'agent-7f3a19c02b41', 'name': 'Researcher', 'status': 'registered'}

    # List
    listing = await client.agents.list()
    for a in listing["agents"]:
        print(a["agent_id"], a["name"], a["role"], a["model"])

    # Get full AgentConfig
    detail = await client.agents.get(agent["agent_id"])
    print(detail["sandbox_type"], detail["tools"])

    # Delete
    await client.agents.delete(agent["agent_id"])
```

`create()` accepts arbitrary extra keyword arguments and folds them into the JSON body, so every `AgentConfig` field is reachable: `agent_id`, `tools`, `memory_enabled`, `sandbox_type`, `metadata`.

### Supplying tools

```python
agent = await client.agents.create(
    name="FileWorker",
    role="worker",
    tools=[
        {
            "name": "read_file",
            "description": "Read the contents of a file",
            "parameters": {
                "type": "object",
                "properties": {"path": {"type": "string"}},
                "required": ["path"],
            },
            "required_permissions": ["tool:execute"],
            "timeout": 30,
        }
    ],
    sandbox_type="process",
)
```

## Workflows

```python
async with Mesh() as mesh:
    researcher = {
        "agent_id": "agent-researcher01",
        "name": "Researcher",
        "role": "worker",
        "provider": "openai",
        "model": "gpt-5.6-luna",
        "system_prompt": "Research the topic and return findings.",
    }
    writer = {
        "agent_id": "agent-writer0001",
        "name": "Writer",
        "role": "worker",
        "provider": "anthropic",
        "model": "claude-sonnet-5",
        "system_prompt": "Turn findings into prose.",
    }

    created = await mesh.workflows.create(
        name="Content Pipeline",
        topology="sequential",
        agents=[researcher, writer],
        description="Research a topic then write it up",
    )
    wf_id = created["workflow_id"]

    result = await mesh.workflows.execute(
        wf_id,
        workflow={
            "workflow_id": wf_id,
            "name": "Content Pipeline",
            "description": "Research a topic then write it up",
            "topology": "sequential",
            "agents": [researcher, writer],
        },
    )
    print(result["status"], result["duration"])
    for agent_id, output in result["results"].items():
        print(agent_id, "->", output)
```

`execute()` posts the **full definition** in the body — the server does not persist definitions between the create and execute calls, so always pass `workflow=`. Omitting it sends a minimal stub with no agents and returns an empty result.

### Topologies

```python
# Parallel fan-out; each agent gets the same task, 60s collection timeout per agent
await mesh.workflows.execute(wf_id, workflow={**definition, "topology": "parallel"})

# DAG with explicit dependencies
await mesh.workflows.execute(wf_id, workflow={
    **definition,
    "topology": "dag",
    "edges": [{"from": "agent-researcher01", "to": "agent-writer0001"}],
})

# Router: agents[0] routes, agents[1:] are workers
await mesh.workflows.execute(wf_id, workflow={
    **definition,
    "topology": "router",
    "agents": [router_agent, sql_worker, python_worker],
})

# Swarm: decentralised peers
await mesh.workflows.execute(wf_id, workflow={**definition, "topology": "swarm"})
```

### Monitoring runs

```python
executions = await mesh.workflows.list_executions()
for e in executions["executions"]:
    print(e["execution_id"], e["status"], f"{e['current_step']}/{e['total_steps']}")

detail = await mesh.workflows.get_execution("exec-11c9e0a4bb52")
```

`get_execution` only resolves while a run is **in flight** — completed runs are removed from the active map and return 404. Keep the response of `execute()` as the terminal record.

Cancelling has no SDK method; call it directly:

```python
r = await mesh.client._client.post("/api/v1/workflows/executions/exec-11c9e0a4bb52/cancel")
r.raise_for_status()
```

## Sessions and peer discovery

```python
async with Mesh() as mesh:
    sessions = await mesh.sessions.list()
    print(f"{sessions['total']} active sessions")
    for s in sessions["sessions"]:
        print(s["session_id"], s["agent_id"], s["status"], s["last_active"])

    peers = await mesh.sessions.list_peers("sess-6b0f4ad91e27")
    print([p["agent_id"] for p in peers["peers"]])
```

Peers exclude the caller and any session whose status is not `idle`, `running` or `waiting`.

## Messages and handoff

```python
async with Mesh() as mesh:
    sent = await mesh.messages.send(
        to="agent-researcher01",
        content={"task": "Summarise Q3 revenue"},
        message_type="task",     # task|result|query|response|notification|heartbeat|handoff|error
    )
    print(sent["message_id"], sent["status"])

    handed = await mesh.messages.handoff(
        from_session="sess-6b0f4ad91e27",
        to_session="sess-9a41c7e3d508",
        content={"task": "Continue the analysis", "findings": [...]},
        context_summary="Research phase complete; 12 sources gathered.",
    )
    print(handed["message_id"])
```

`send()` fills `sender_id` with the literal `"sdk"`. Omitting `receiver_id` (not exposed by `send()`) would broadcast — use the raw client for that:

```python
await mesh.client._client.post("/api/v1/messages", json={
    "message_type": "notification",
    "sender_id": "sdk",
    "content": {"event": "deployment_finished"},
})
```

> The handoff endpoint declares `from_session`, `to_session` and `context_summary` as query parameters and `content` as the body. If a call returns 422, move the scalars into the query string:
> ```python
> await mesh.client._client.post(
>     "/api/v1/messages/handoff",
>     params={"from_session": a, "to_session": b, "context_summary": "..."},
>     json={"task": "Continue"},
> )
> ```

## Providers

```python
async with Mesh() as mesh:
    available = await mesh.providers.list()
    print(available["providers"])   # only providers with a configured api_key

    reply = await mesh.providers.chat(
        provider="openai",
        messages=[
            {"role": "system", "content": "You are terse."},
            {"role": "user", "content": "Name three ways to scale a message bus."},
        ],
        model="gpt-5.6-luna",
        temperature=0.2,
    )
    print(reply["content"])
    print(reply["usage"], reply["finish_reason"])
```

Configured providers: `openai`, `anthropic`, `deepseek`, `gemini`, `qwen`, `zhipu`, `kimi`, `minimax`, `ollama`, `local`, plus custom OpenAI-compatible endpoints. See [providers.md](providers.md).

## Tools

```python
async with Mesh() as mesh:
    tools = await mesh.tools.list()
    for t in tools["tools"]:
        print(f"{t['name']:20} {t['description']}")

    now = await mesh.tools.execute("get_current_time", {})
    print(now["result"])

    content = await mesh.tools.execute("read_file", {"path": "README.md"})
    print(content["result"][:200])

    parsed = await mesh.tools.execute("parse_json", {"json_string": '{"a": 1}'})
    print(parsed["result"])          # {'a': 1}
```

Every tool execution is written to the audit log when `security.audit.log_all_tool_calls` is true — including the full parameter dict, so never pass secrets as tool arguments.

## Streaming with WebSocket

The SDK has no WebSocket helper; use `websockets` alongside it:

```python
import asyncio
import json

import websockets
from agentmesh_sdk import AgentMeshClient


async def observe(session_id: str) -> None:
    async with websockets.connect(f"ws://localhost:8000/ws/{session_id}") as ws:
        async for raw in ws:
            frame = json.loads(raw)
            print(f"[{frame['type']}] {frame['sender']}: {frame['content']}")


async def main() -> None:
    watcher = asyncio.create_task(observe("ui-observer-1"))
    async with AgentMeshClient() as client:
        await client.agents.create(name="Worker", role="worker")
        await asyncio.sleep(5)
    watcher.cancel()


asyncio.run(main())
```

Reconnect rules and frame schema: [websocket.md](../api/websocket.md).

## Authentication

```python
# API key
client = AgentMeshClient(base_url="https://agentmesh.example.com", api_key="am_live_...")

# JWT bearer
client = AgentMeshClient(base_url="https://agentmesh.example.com")
client._client.headers["Authorization"] = f"Bearer {jwt}"
```

Mint a token server-side:

```python
from agentmesh.security import get_auth_manager

token = get_auth_manager().create_access_token("ci-pipeline", role="operator")
```

## Error handling

```python
import httpx

from agentmesh_sdk import AgentMeshClient


async def safe_get(client: AgentMeshClient, agent_id: str):
    try:
        return await client.agents.get(agent_id)
    except httpx.HTTPStatusError as exc:
        status = exc.response.status_code
        if status == 404:
            return None
        if status == 400:
            body = exc.response.json()
            raise RuntimeError(f"{body['error']}: {body['message']}") from exc
        if status == 422:
            raise ValueError(exc.response.json()["detail"]) from exc
        raise
    except httpx.TimeoutException:
        raise TimeoutError("AgentMesh did not respond within the client timeout")
```

Domain errors (`WORKFLOW_ERROR`, `TOOL_EXECUTION_ERROR`, `RATE_LIMIT_ERROR`, …) arrive as HTTP 400 with `{"error", "message", "details"}`. `RATE_LIMIT_ERROR` carries `details.retry_after` in seconds.

### Retry with backoff

```python
import asyncio
import random

import httpx


async def with_retry(coro_factory, attempts: int = 4):
    for i in range(attempts):
        try:
            return await coro_factory()
        except (httpx.TimeoutException, httpx.ConnectError):
            if i == attempts - 1:
                raise
            await asyncio.sleep(min(2 ** i, 10) * (0.8 + random.random() * 0.4))
        except httpx.HTTPStatusError as exc:
            if exc.response.status_code == 400 and exc.response.json().get("error") == "RATE_LIMIT_ERROR":
                await asyncio.sleep(exc.response.json()["details"].get("retry_after", 60))
                continue
            raise


agents = await with_retry(lambda: client.agents.list())
```

## Complete example: research pipeline

```python
"""Create three agents, run a sequential workflow, stream progress."""

import asyncio
import json

import websockets

from agentmesh_sdk import AgentMeshClient, WorkflowsAPI

BASE = "http://localhost:8000"
WS = "ws://localhost:8000"

AGENTS = [
    {
        "agent_id": "agent-researcher01",
        "name": "Researcher",
        "role": "worker",
        "provider": "openai",
        "model": "gpt-5.6-luna",
        "system_prompt": "Gather facts and return them as bullet points.",
        "temperature": 0.2,
    },
    {
        "agent_id": "agent-writer0001",
        "name": "Writer",
        "role": "worker",
        "provider": "anthropic",
        "model": "claude-sonnet-5",
        "system_prompt": "Turn bullet points into a two-paragraph brief.",
        "temperature": 0.7,
    },
    {
        "agent_id": "agent-reviewer001",
        "name": "Reviewer",
        "role": "reviewer",
        "provider": "openai",
        "model": "gpt-5.6-luna",
        "system_prompt": "Check the brief for accuracy and flag issues.",
        "temperature": 0.0,
    },
]


async def observe(stop: asyncio.Event) -> None:
    async with websockets.connect(f"{WS}/ws/pipeline-observer") as ws:
        while not stop.is_set():
            try:
                raw = await asyncio.wait_for(ws.recv(), timeout=1.0)
            except asyncio.TimeoutError:
                continue
            frame = json.loads(raw)
            print(f"  · [{frame['type']}] {frame['sender']}")


async def main() -> None:
    stop = asyncio.Event()
    watcher = asyncio.create_task(observe(stop))

    async with AgentMeshClient(base_url=BASE) as client:
        workflows = WorkflowsAPI(client._client)

        print("Registering agents...")
        for spec in AGENTS:
            created = await client.agents.create(**spec)
            print(f"  {created['agent_id']}  {created['name']}")

        definition = {
            "name": "Research Brief",
            "description": "Produce a reviewed brief on multi-agent orchestration",
            "topology": "sequential",
            "agents": AGENTS,
            "timeout": 900,
        }

        created = await workflows.create(**{
            "name": definition["name"],
            "topology": definition["topology"],
            "agents": AGENTS,
            "description": definition["description"],
        })
        wf_id = created["workflow_id"]
        definition["workflow_id"] = wf_id

        print(f"\nExecuting {wf_id} ({definition['topology']})...")
        run = await workflows.execute(wf_id, workflow=definition)

        print(f"\nStatus:   {run['status']}")
        print(f"Duration: {run['duration']:.2f}s")
        for agent_id, output in run["results"].items():
            print(f"  {agent_id}: {str(output)[:120]}")
        for err in run["errors"]:
            print(f"  ERROR: {err}")

        print("\nCleaning up...")
        for spec in AGENTS:
            await client.agents.delete(spec["agent_id"])

    stop.set()
    watcher.cancel()


if __name__ == "__main__":
    asyncio.run(main())
```

## Testing against a fake server

`httpx` supports a mock transport, so SDK code is testable without a running API:

```python
import httpx
import pytest

from agentmesh_sdk import AgentMeshClient


@pytest.mark.asyncio
async def test_create_agent():
    def handler(request: httpx.Request) -> httpx.Response:
        assert request.url.path == "/api/v1/agents"
        return httpx.Response(201, json={"agent_id": "agent-test", "name": "T", "status": "registered"})

    client = AgentMeshClient()
    client._client = httpx.AsyncClient(transport=httpx.MockTransport(handler), base_url="http://test")

    result = await client.agents.create(name="T")
    assert result["agent_id"] == "agent-test"
    await client.close()
```

## Related

- [SDK Overview](../api/sdk.md)
- [TypeScript SDK Guide](sdk-typescript.md)
- [REST API Reference](../api/reference.md)
- [WebSocket API](../api/websocket.md)
- [Examples](examples.md)
