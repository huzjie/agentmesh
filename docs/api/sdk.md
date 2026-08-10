# SDK Overview

AgentMesh ships client libraries under [`sdk/`](../../sdk/). This page compares them and shows the shortest path to a working call in each. For task-oriented walkthroughs see [sdk-python.md](../guides/sdk-python.md) and [sdk-typescript.md](../guides/sdk-typescript.md).

## Status

| SDK | Location | Package | Status |
|-----|----------|---------|--------|
| Python | [`sdk/python/`](../../sdk/python/) | `agentmesh-sdk` | Implemented — async, `httpx`-based |
| TypeScript | [`sdk/typescript/`](../../sdk/typescript/) | `@agentmesh/sdk` | Scaffold only (`src/` is empty). Use the documented `fetch` client in [sdk-typescript.md](../guides/sdk-typescript.md) until it lands. |

Both target the same REST surface documented in [reference.md](reference.md), so anything either SDK cannot do yet can be done with a plain HTTP call.

## Python quick start

```bash
pip install -e sdk/python
```

```python
import asyncio

from agentmesh_sdk import AgentMeshClient


async def main() -> None:
    async with AgentMeshClient(base_url="http://localhost:8000") as client:
        health = await client.health()
        print(health["status"], health["version"])

        agent = await client.agents.create(
            name="researcher",
            role="worker",
            provider="openai",
            model="gpt-5.6-luna",
        )
        print(agent["agent_id"])

        listing = await client.agents.list()
        print(f"{listing['total']} agents registered")


asyncio.run(main())
```

### Constructor

```python
AgentMeshClient(
    base_url: str = "http://localhost:8000",
    api_key: str | None = None,
    timeout: float = 60.0,
)
```

`api_key` is sent as the `X-API-Key` header — the header name the server expects (`security.api_key.header_name`). The client is an `httpx.AsyncClient` wrapper and supports `async with`; otherwise call `await client.close()`.

### Known gap

`AgentMeshClient` currently exposes only the `agents` property. The `SessionsAPI`, `WorkflowsAPI`, `MessagesAPI`, `ProvidersAPI` and `ToolsAPI` classes are implemented in the same module but are not attached to the client, so `client.tools.list()` raises `AttributeError`. Instantiate them directly against the client's transport:

```python
from agentmesh_sdk import AgentMeshClient, ToolsAPI, WorkflowsAPI

async with AgentMeshClient() as client:
    tools = ToolsAPI(client._client)
    workflows = WorkflowsAPI(client._client)

    print(await tools.list())
    print(await workflows.list_executions())
```

Tracked in [roadmap.md](../roadmap.md); `examples/sdk_usage.py` assumes the wired-up form.

## TypeScript quick start

Until the package is published, a ~40-line typed client covers the whole API:

```ts
export class AgentMeshClient {
  constructor(
    private readonly baseUrl = "http://localhost:8000",
    private readonly apiKey?: string,
  ) {}

  private async request<T>(method: string, path: string, body?: unknown): Promise<T> {
    const res = await fetch(`${this.baseUrl}${path}`, {
      method,
      headers: {
        "Content-Type": "application/json",
        ...(this.apiKey ? { "X-API-Key": this.apiKey } : {}),
      },
      body: body === undefined ? undefined : JSON.stringify(body),
    });
    if (!res.ok) throw new Error(`${method} ${path} -> ${res.status} ${await res.text()}`);
    return res.json() as Promise<T>;
  }

  health = () => this.request<{ status: string; version: string }>("GET", "/health");

  createAgent = (body: Record<string, unknown>) =>
    this.request("POST", "/api/v1/agents", body);

  listAgents = () => this.request("GET", "/api/v1/agents");
}
```

Full version with every endpoint, types, and WebSocket support: [sdk-typescript.md](../guides/sdk-typescript.md).

## Coverage matrix

| Capability | REST endpoint | Python SDK | TS SDK |
|------------|---------------|:----------:|:------:|
| Health check | `GET /health` | `client.health()` | documented client |
| Readiness | `GET /health/ready` | — | documented client |
| Create agent | `POST /api/v1/agents` | `agents.create()` | documented client |
| List agents | `GET /api/v1/agents` | `agents.list()` | documented client |
| Get agent | `GET /api/v1/agents/{id}` | `agents.get()` | documented client |
| Delete agent | `DELETE /api/v1/agents/{id}` | `agents.delete()` | documented client |
| List sessions | `GET /api/v1/sessions` | `SessionsAPI.list()`¹ | documented client |
| List peers | `GET /api/v1/sessions/{id}/peers` | `SessionsAPI.list_peers()`¹ | documented client |
| Create workflow | `POST /api/v1/workflows` | `WorkflowsAPI.create()`¹ | documented client |
| Execute workflow | `POST /api/v1/workflows/{id}/execute` | `WorkflowsAPI.execute()`¹ | documented client |
| List executions | `GET /api/v1/workflows/executions` | `WorkflowsAPI.list_executions()`¹ | documented client |
| Get execution | `GET /api/v1/workflows/executions/{id}` | `WorkflowsAPI.get_execution()`¹ | documented client |
| Cancel execution | `POST /api/v1/workflows/executions/{id}/cancel` | — | documented client |
| Send message | `POST /api/v1/messages` | `MessagesAPI.send()`¹ | documented client |
| Handoff | `POST /api/v1/messages/handoff` | `MessagesAPI.handoff()`¹ | documented client |
| List providers | `GET /api/v1/providers` | `ProvidersAPI.list()`¹ | documented client |
| Provider chat | `POST /api/v1/providers/{name}/chat` | `ProvidersAPI.chat()`¹ | documented client |
| List tools | `GET /api/v1/tools` | `ToolsAPI.list()`¹ | documented client |
| Execute tool | `POST /api/v1/tools/{name}/execute` | `ToolsAPI.execute()`¹ | documented client |
| Audit log | `GET /api/v1/audit` | — | documented client |
| Metrics | `GET /metrics` | — | documented client |
| Message stream | `ws://host/ws/{session_id}` | `websockets` (see [websocket.md](websocket.md)) | native `WebSocket` |

¹ Class exists but must be constructed manually — see [Known gap](#known-gap).

## Authentication

Both SDKs send credentials as headers:

```python
AgentMeshClient(base_url="https://agentmesh.example.com", api_key="am_live_...")
```

```ts
new AgentMeshClient("https://agentmesh.example.com", "am_live_...");
```

For JWT bearer tokens, set the header explicitly:

```python
import httpx
from agentmesh_sdk import AgentMeshClient

client = AgentMeshClient()
client._client.headers["Authorization"] = f"Bearer {jwt}"
```

Note that the server's auth dependency is currently a stub that grants admin to every request — see [security.md](../architecture/security.md). Send credentials anyway so your clients keep working once real enforcement is enabled.

## Error handling

Server-side `AgentMeshError` subclasses are rendered by a global handler as **HTTP 400** with:

```json
{"error": "WORKFLOW_ERROR", "message": "DAG deadlock detected", "details": {"workflow_id": "wf-8c21ab04f7d3"}}
```

Other statuses come from FastAPI itself: `404` (not found), `422` (request validation), `503` (orchestrator or message bus unavailable).

```python
import httpx

try:
    await client.agents.get("agent-missing")
except httpx.HTTPStatusError as exc:
    if exc.response.status_code == 404:
        print("no such agent")
    else:
        payload = exc.response.json()
        print(payload.get("error"), payload.get("message"))
```

Error codes you may encounter: `INTERNAL_ERROR`, `CONFIGURATION_ERROR`, `AGENT_NOT_FOUND`, `AGENT_TIMEOUT`, `WORKFLOW_ERROR`, `SANDBOX_ERROR`, `MESSAGE_BUS_ERROR`, `PROVIDER_ERROR`, `AUTHENTICATION_ERROR`, `AUTHORIZATION_ERROR`, `RATE_LIMIT_ERROR`, `VALIDATION_ERROR`, `TOOL_EXECUTION_ERROR`.

## Choosing an approach

| Situation | Use |
|-----------|-----|
| Python service, backend automation, notebooks | Python SDK |
| Dashboard, browser app, Node tooling | TypeScript client from [sdk-typescript.md](../guides/sdk-typescript.md) |
| Shell scripts, CI steps | `curl` against [reference.md](reference.md), or the [CLI](../guides/cli.md) |
| Embedding the engine in-process (no HTTP) | Import `agentmesh.orchestrator` / `agentmesh.message_bus` directly — see [examples.md](../guides/examples.md) |

## Related

- [Python SDK Guide](../guides/sdk-python.md)
- [TypeScript SDK Guide](../guides/sdk-typescript.md)
- [REST API Reference](reference.md)
- [WebSocket API](websocket.md)
- [Examples](../guides/examples.md)
