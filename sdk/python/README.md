# AgentMesh Python SDK

Async client for the [AgentMesh](../../README.md) enterprise multi-agent
orchestration platform. Talks to the FastAPI server in
[`src/agentmesh/api`](../../src/agentmesh/api/__init__.py) over REST and
WebSocket.

- Fully typed (pydantic v2 models mirroring the server's domain models)
- Fluent `AgentBuilder` / `WorkflowBuilder`
- Automatic retries on connection errors and `502/503/504`
- Structured exception hierarchy mapped from the server's error contract
- `agentmesh-cli` console script

## Install

```bash
pip install -e sdk/python          # from the repo root
# or
pip install agentmesh-sdk
```

Dependencies: `httpx>=0.27`, `pydantic>=2.0`, `websockets>=13.0`.

## Connect

```python
from agentmesh_sdk import AgentMeshClient

client = AgentMeshClient("http://localhost:8000", api_key="dev-key")
```

The API key is sent as `X-API-Key` — the header name configured in
`security.api_key.header_name` (`config/default.yaml`). A JWT can be passed
instead with `token=...`, which becomes `Authorization: Bearer <token>`.

Everything can also come from the environment:

| Variable | Default | Purpose |
| --- | --- | --- |
| `AGENTMESH_BASE_URL` | `http://localhost:8000` | API root |
| `AGENTMESH_API_KEY` | – | value of the `X-API-Key` header |
| `AGENTMESH_API_KEY_HEADER` | `X-API-Key` | header name |
| `AGENTMESH_TOKEN` | – | JWT bearer token |
| `AGENTMESH_TIMEOUT` | `60` | request timeout (s) |
| `AGENTMESH_MAX_RETRIES` | `2` | retries on transport errors / 5xx |
| `AGENTMESH_RETRY_BACKOFF` | `0.5` | exponential backoff base (s) |
| `AGENTMESH_VERIFY_SSL` | `true` | TLS verification |

```python
from agentmesh_sdk import AgentMeshClient, load_config

client = AgentMeshClient(config=load_config())                    # env only
client = AgentMeshClient(config=load_config({"timeout": 120}))    # env + overrides
```

## Agents

```python
import asyncio
from agentmesh_sdk import AgentBuilder, AgentMeshClient, AgentRole

async def main() -> None:
    async with AgentMeshClient("http://localhost:8000") as client:
        researcher = await client.create_agent(
            AgentBuilder("Researcher")
            .role(AgentRole.WORKER)
            .provider("openai", model="gpt-5.6-luna")
            .prompt("You research topics and return structured findings.")
            .sampling(temperature=0.3, max_tokens=2048)
            .tool("web_fetch", "Fetch a URL")
            .permission("tool:execute")
            .build()
        )

        for summary in await client.list_agents():
            print(summary)                       # agent_id, name, role, model

        full = await client.get_agent(researcher.agent_id)
        print(full.system_prompt, full.temperature)

        await client.delete_agent(researcher.agent_id)

asyncio.run(main())
```

`create_agent` also accepts plain keywords:

```python
agent = await client.create_agent(name="Writer", role="worker", provider="anthropic",
                                  model="claude-sonnet-5")
```

## Workflows

```python
from agentmesh_sdk import WorkflowBuilder, WorkflowTopology

workflow = (
    WorkflowBuilder("Research pipeline")
    .describe("Summarise the state of multi-agent orchestration")
    .topology(WorkflowTopology.SEQUENTIAL)
    .chain(planner, researcher, writer)   # also wires from/to edges
    .timeout(600)
    .retries(2)
    .build()
)

run = await client.run_workflow(workflow)
print(run.status.value, run.duration)
print(run.result_for(writer))

for execution in await client.list_workflows():
    print(execution)                       # live executions

await client.cancel_execution(run.execution_id)
```

`.chain()` records `{"from": ..., "to": ...}` edges, so the same builder covers
`dag` too:

```python
dag = (
    WorkflowBuilder("Fan-in")
    .topology(WorkflowTopology.DAG)
    .steps([scout_a, scout_b, merger])
    .edge(scout_a, merger)
    .edge(scout_b, merger)
    .build()
)
```

Run a single agent (submitted as a one-step sequential workflow):

```python
result = await client.run_agent(researcher, "List three orchestration patterns")
```

## Messaging

`receiver_id` is the **session id** the target agent listens on — the message
bus keys its queues by session.

```python
message_id = await client.send_message(
    to="sess-writer",
    content={"task": "Draft the executive summary"},
    sender_id="sess-planner",
    message_type="task",
)

# cross-session task delegation
await client.handoff(
    from_session="sess-planner",
    to_session="sess-writer",
    content={"task": "Continue from the outline"},
    context_summary="Outline complete, 5 sections",
)

# drain queued messages (WebSocket under the hood)
for frame in await client.list_messages("sess-writer", limit=10, timeout=2.0):
    print(frame.message_type.value, frame.sender_id, frame.content)

# or stream them
async for frame in client.stream_messages("sess-writer", idle_timeout=30):
    print(frame)
```

`MessageThread` keeps a correlated conversation locally:

```python
from agentmesh_sdk import MessageThread

thread = MessageThread(participants=["sess-planner", "sess-writer"])
task = thread.post("sess-planner", "sess-writer", "Draft section 1")
thread.post_reply(task, "Draft ready", sender_id="sess-writer")
print(thread.transcript())
print(thread.pending_replies())
```

## Tools, providers, metrics

```python
for tool in await client.list_tools():
    print(tool["name"], "-", tool["description"])

now = await client.execute_tool("get_current_time", {})
files = await client.execute_tool("list_files", {"path": ".", "pattern": "*.py"})

print(await client.list_providers())
answer = await client.provider_chat(
    "openai",
    [{"role": "user", "content": "One sentence on agent meshes."}],
    model="gpt-5.6-luna",
    temperature=0.2,
)
print(answer["content"], answer["usage"])

print(await client.get_metrics())
print(await client.list_sessions())
print(await client.list_peers("sess-planner"))
print(await client.list_audit(action="tool_call", limit=20))
```

## Errors

```python
from agentmesh_sdk import (
    AgentMeshError, AgentMeshAPIError, NotFoundError,
    RateLimitError, ToolExecutionError, ConnectionError,
)

try:
    await client.get_agent("agent-does-not-exist")
except NotFoundError as exc:
    print(exc.status_code, exc.message)      # 404 Agent not found
except RateLimitError as exc:
    print("retry after", exc.retry_after)
except ConnectionError:
    print("server unreachable")
except AgentMeshError as exc:
    print(exc.code, exc.details)
```

`AgentMeshAPIError` understands both server error shapes: the
`{"error", "message", "details"}` body produced by the `AgentMeshError`
handler, and FastAPI's `{"detail": ...}`.

## CLI

Installed as `agentmesh-cli` (`agentmesh_sdk.client:main`):

```bash
agentmesh-cli health
agentmesh-cli --base-url http://localhost:8000 agents
agentmesh-cli create-agent Researcher --role worker --provider openai --model gpt-5.6-luna
agentmesh-cli run-agent agent-1a2b3c4d5e6f "Summarise the changelog"
agentmesh-cli tools
agentmesh-cli run-tool list_files --params '{"path": ".", "pattern": "*.md"}'
agentmesh-cli send sess-writer "hello" --sender cli
agentmesh-cli listen sess-writer --timeout 30
agentmesh-cli metrics
```

## Endpoint mapping

| SDK | HTTP |
| --- | --- |
| `health()` / `ready()` | `GET /health`, `GET /health/ready` |
| `get_metrics()` | `GET /metrics` |
| `create_agent()` | `POST /api/v1/agents` |
| `list_agents()` | `GET /api/v1/agents` |
| `get_agent()` | `GET /api/v1/agents/{agent_id}` |
| `delete_agent()` | `DELETE /api/v1/agents/{agent_id}` |
| `run_agent()` | `POST /api/v1/workflows/{workflow_id}/execute` (1-step sequential) |
| `create_workflow()` | `POST /api/v1/workflows` |
| `run_workflow()` | `POST /api/v1/workflows/{workflow_id}/execute` |
| `list_workflows()` | `GET /api/v1/workflows/executions` |
| `get_execution()` | `GET /api/v1/workflows/executions/{execution_id}` |
| `cancel_execution()` | `POST /api/v1/workflows/executions/{execution_id}/cancel` |
| `send_message()` | `POST /api/v1/messages` |
| `handoff()` | `POST /api/v1/messages/handoff` |
| `list_messages()` / `stream_messages()` | `WS /ws/{session_id}` |
| `list_sessions()` | `GET /api/v1/sessions` |
| `list_peers()` | `GET /api/v1/sessions/{session_id}/peers` |
| `list_tools()` | `GET /api/v1/tools` |
| `execute_tool()` | `POST /api/v1/tools/{tool_name}/execute` |
| `list_providers()` | `GET /api/v1/providers` |
| `provider_chat()` | `POST /api/v1/providers/{provider_name}/chat` |
| `list_audit()` | `GET /api/v1/audit` |

Three routes need care because of how FastAPI binds their parameters — the SDK
handles it for you:

- `POST /api/v1/messages/handoff` — `from_session`, `to_session` and
  `context_summary` are **query** parameters; `content` is the JSON body.
- `POST /api/v1/providers/{name}/chat` — `messages` is the JSON body (a bare
  array); `model`, `temperature`, `max_tokens` are **query** parameters.
- `POST /api/v1/tools/{name}/execute` — the parameter object *is* the body, not
  a `{"params": ...}` wrapper.

Two capabilities have no dedicated route:

- **run one agent** → wrapped as a one-step `sequential` workflow.
- **list workflow definitions** → the server keeps no catalogue, so
  `list_workflows()` returns the live execution registry
  (`GET /api/v1/workflows/executions`).
- **message history** → messages live in the bus queues, so `list_messages()`
  drains `WS /ws/{session_id}` with an idle timeout.

## Runnable example

```bash
python -m agentmesh.api.server &                 # or: agentmesh serve
python sdk/python/examples/quickstart_sdk.py
```

See [`examples/quickstart_sdk.py`](examples/quickstart_sdk.py) and the
repository-level [`examples/`](../../examples) directory.
