# FAQ

Answers grounded in the current codebase. Where behaviour is a known gap rather
than a design choice, it says so and links to the [roadmap](roadmap.md).

---

## General

### What exactly is AgentMesh?

A multi-agent orchestration platform. You declare agents (`AgentConfig`), group
them into a workflow with a topology, and the `WorkflowOrchestrator` runs them
while a `MessageBus` carries messages between their sessions. A FastAPI server
exposes all of this over REST and WebSocket, and a React dashboard sits on top.

### What are the moving parts?

| Component | Module | Role |
| --- | --- | --- |
| Core models | `agentmesh.core.models` | Pydantic v2 schemas and enums |
| Message bus | `agentmesh.message_bus` | Routing, queues, persistence, handoff/query protocols |
| Orchestrator | `agentmesh.orchestrator` | Executes workflows across five topologies |
| Providers | `agentmesh.providers` | 10+ LLM backends behind one interface |
| Tools | `agentmesh.tools` | 9 built-in callable tools |
| Security | `agentmesh.security` | JWT, API keys, RBAC, rate limiting, audit |
| API | `agentmesh.api` | FastAPI app, REST + WebSocket |
| CLI | `agentmesh.cli` | Typer command-line interface |

### Which Python versions are supported?

`requires-python = ">=3.11"` in `pyproject.toml`. The Docker image is built on
`python:3.12-slim`, so 3.12 is the best-tested target.

### Is it production-ready?

The orchestration and messaging core is solid. Several operational edges are
not: `get_token_payload` is a stub that returns an admin principal, the
WebSocket endpoint has no authentication, `execute_shell`/`execute_python` are
not sandboxed by default, and audit/message stores are in-memory. Read
[Security architecture](architecture/security.md#hardening-checklist) before
exposing an instance to untrusted users.

---

## Workflows and topologies

### Which topologies exist?

Exactly five, from `WorkflowTopology` in `agentmesh.core.models`:

| Value | Behaviour |
| --- | --- |
| `sequential` | Agents run one after another; each receives the previous output |
| `parallel` | All agents run concurrently on the same input; results collected |
| `dag` | Agents run according to `WorkflowDefinition.edges` dependency order |
| `router` | A dispatcher agent selects which downstream agent handles the input |
| `swarm` | Agents collaborate freely over the bus until a termination condition |

There is no `hierarchical`, `debate`, or `reducer` topology. If you saw those
names elsewhere, they do not exist in this codebase — use `dag` for
supervisor/worker trees, `parallel` + a reviewer for debate-style patterns, and
`sequential` with a final aggregator for reduction.

### How do I pick one?

- One clear pipeline of stages → `sequential`
- Same task, several independent perspectives → `parallel`
- Stages with real dependencies and fan-in/fan-out → `dag`
- Classify-then-delegate → `router`
- Open-ended collaboration with peer messaging → `swarm`

### What is the maximum workflow size?

`orchestrator.max_agents_per_workflow: 50` and `workflow_timeout: 3600`
(seconds) in `config/default.yaml`. Both are configurable.

### Does a failed agent abort the whole workflow?

`WorkflowStatus` includes `partial`, so an execution can finish with some agents
succeeded and some failed rather than collapsing to `failed`. Retry behaviour is
governed by `orchestrator.auto_retry: true` and `max_retries: 3`.

### Why is `WorkflowExecution.agent_states` shaped oddly?

It is annotated `Dict[str, AgentState]` but the orchestrator populates it with
`SessionInfo` objects. Read it defensively — do not assume `AgentState` fields
are present. Fixing the annotation is on the [roadmap](roadmap.md#core).

---

## Messaging

### Redis or in-memory?

`message_bus.backend: "redis"` is the default. If Redis is unreachable, the bus
falls back to an in-memory backend so single-process development works with no
infrastructure. **In-memory means no cross-replica routing** — with
`replicaCount: 3` and no Redis, a message sent on pod A can never reach a
session living on pod B. Always run Redis in production.

### How large can a message be?

`message_bus.max_message_size: 1048576` — 1 MiB. Each session queue is an
`asyncio.Queue` with `maxsize=1000`; a session that stops consuming will
eventually block its producers.

### What is the difference between handoff and query?

- **Handoff** (`MessageType.HANDOFF`, `MessagePriority.HIGH`) transfers work
  plus a `context_summary` to another session. Fire-and-forget.
- **Query** (`MessageType.QUERY` → `MessageType.RESPONSE`) is a request/response
  round trip matched by `correlation_id`, with a timeout.

See [Cross-session messaging](guides/cross-session.md).

### Why does `POST /api/v1/messages/handoff` return 422?

Because of how the endpoint is declared: `from_session`, `to_session`, and
`context_summary` are **query parameters**, while `content` is the JSON body.
Sending all four in the body fails validation. Correct call:

```bash
curl -X POST "http://localhost:8000/api/v1/messages/handoff?\
from_session=sess-aaa&to_session=sess-bbb&context_summary=research%20done" \
  -H "Content-Type: application/json" \
  -d '{"task": "write the draft"}'
```

This signature is inconsistent with the rest of the API and is slated to move
fully into the body — see [roadmap](roadmap.md#api).

### Do messages survive a restart?

No. The persistence store is in memory, and it has no eviction policy either —
`agentmesh_messages_stored` grows for the life of the process. Alert on its
growth rate ([Observability](guides/observability.md#suggested-alerts)).

### Why does `list_agents` not return the calling session?

By design: it performs peer discovery and returns *other* reachable sessions.
Two registered sessions therefore see one peer each.

---

## Sessions and agents

### What is the difference between an agent and a session?

An **agent** is configuration (`AgentConfig`: name, role, provider, model,
prompt) identified by `agent-<uuid>`. A **session** is a live mailbox on the bus
identified by `sess-<uuid>`. One agent config can back many concurrent sessions.

### What are the ID prefixes?

`agent-`, `msg-`, `wf-`, `exec-`, `sess-`. Never construct these yourself; read
them back from the object the API returns.

### What roles exist?

`AgentRole`: `orchestrator`, `worker`, `reviewer`, `observer`. These describe
the agent's function in a workflow and are distinct from the RBAC roles below.

### Are agents persisted?

The orchestrator's `_agent_registry` is per-process and in-memory. Agents
created via `POST /api/v1/agents` on one replica are invisible to the others and
vanish on restart. For multi-replica deployments today, register the agents you
need at startup rather than relying on the API as a durable store.

---

## Providers

### Which providers are supported?

`openai`, `anthropic`, `deepseek`, `gemini`, `qwen`, `zhipu`, `kimi`,
`minimax`, `ollama`, `local`, `custom` — configured under `providers:` in
`config/default.yaml`, each with `api_base`, `api_key`, and `default_model`.

### How do I supply API keys?

Environment variables, interpolated into the config via `${VAR}`:

```bash
export OPENAI_API_KEY=sk-...
export ANTHROPIC_API_KEY=sk-ant-...
export DEEPSEEK_API_KEY=...
```

In Kubernetes these come from the Secret created by the chart. Never commit keys
to `config/*.yaml`.

### Can I point a provider at a self-hosted endpoint?

Yes. `ollama` and `local` default to `http://localhost:11434/v1`. Override any
provider's base URL:

```bash
export AGENTMESH_PROVIDERS__OPENAI__API_BASE=https://my-gateway.internal/v1
```

### What does `allow_arbitrary_endpoints` do?

Under `providers.custom` it defaults to `false`, which prevents callers from
making the server issue requests to arbitrary URLs — an SSRF guard. Leave it off
unless you fully trust every caller.

### Do I need keys to run the examples?

No. `examples/quickstart.py` exercises the orchestrator and bus without real
completions. Keys only change the content of the results.

---

## Configuration

### How is configuration resolved?

Four layers, later wins:

1. `config/default.yaml`
2. `config/{AGENTMESH_ENV}.yaml` (e.g. `config/production.yaml`)
3. `${VAR}` interpolation inside the YAML
4. `AGENTMESH_*` environment variables

### How do I override a nested key?

Uppercase the path and join with double underscores:

| Config path | Environment variable |
| --- | --- |
| `app.log_level` | `AGENTMESH_APP__LOG_LEVEL` |
| `server.port` | `AGENTMESH_SERVER__PORT` |
| `database.url` | `AGENTMESH_DATABASE__URL` |
| `redis.url` | `AGENTMESH_REDIS__URL` |
| `message_bus.backend` | `AGENTMESH_MESSAGE_BUS__BACKEND` |
| `security.rate_limit.requests_per_minute` | `AGENTMESH_SECURITY__RATE_LIMIT__REQUESTS_PER_MINUTE` |
| `monitoring.tracing.endpoint` | `AGENTMESH_MONITORING__TRACING__ENDPOINT` |

`AGENTMESH_JWT_SECRET` is a special flat variable referenced directly as
`${AGENTMESH_JWT_SECRET}` by `security.jwt.secret_key`.

### Only `config/default.yaml` ships — is that a problem?

No. Environment-specific files are optional; if `config/{AGENTMESH_ENV}.yaml`
is absent the layer is skipped. Add `config/staging.yaml` and set
`AGENTMESH_ENV=staging` when you want one.

---

## Security

### What authentication is available?

JWT (HS256) and API keys (`X-API-Key`, stored as SHA-256, compared with
`hmac.compare_digest`). RBAC has four roles: `admin`, `operator`, `viewer`,
`agent`.

### Why does every request look like an admin?

`get_token_payload` is currently a stub returning an admin `TokenPayload`. The
machinery around it — `verify_token`, `verify_api_key`, `check_permission`,
`require_permission` — is implemented, but the dependency that feeds it is not
wired. **Do not expose an instance publicly until this is fixed.** Tracked on
the [roadmap](roadmap.md#security).

### Is the WebSocket endpoint authenticated?

No. `/ws/{session_id}` accepts any connection and auto-registers a session named
`ws-{session_id}`. Restrict it at the ingress or a gateway until native auth
lands.

### How do I generate a JWT secret?

```bash
openssl rand -hex 32
```

Set it as `AGENTMESH_JWT_SECRET`. In Helm, `config.jwtSecret` feeds the Secret —
supply it with `--set` or an external secret manager, never in a committed
values file.

### Are `execute_shell` and `execute_python` safe?

Not by default. They execute in the API process unless you configure the sandbox
(`sandbox.default_runtime: "docker"`, with `memory_limit: 512m`,
`cpu_limit: 1.0`, `timeout: 300`). An agent with tool access and no sandbox has
the same privileges as the server process. Disable these two tools or enforce
the Docker runtime in any multi-tenant deployment.

### How does rate limiting work?

`RateLimiter` uses a 60-second sliding window, default
`security.rate_limit.requests_per_minute: 100`. Counters are per-process, so
with N replicas the effective cluster limit is N × the configured value. Enforce
global limits at the ingress if you need a hard ceiling.

---

## Deployment

### What is the fastest way to run everything?

```bash
docker compose -f deploy/docker/docker-compose.yml up -d
```

Brings up Postgres (`pgvector/pgvector:pg16`), Redis (`redis:7-alpine`), the
API, and the dashboard.

### What does the image run?

`python:3.12-slim`, multi-stage, non-root `agentmesh` user, `ENTRYPOINT
["python", "-m", "agentmesh.api.server"]`, listening on `8000`.

### How do I install with Helm?

```bash
helm install agentmesh ./deploy/helm \
  --namespace agentmesh --create-namespace \
  --set config.jwtSecret="$(openssl rand -hex 32)"
```

See [Helm deployment](deployment/helm.md).

### Can I run more than one replica?

Yes — `replicaCount: 3` by default — but only with Redis as the bus backend.
Also remember the per-process caveats: agent registry, audit log, message store,
and rate-limit counters are all local to a replica.

### Do I need PostgreSQL?

For the API surface exercised by the quickstart, no. For memory and the vector
store (`memory.backend: "postgresql"`, `pgvector`, `embedding_dim: 1536`), yes.
The compose file and chart both provision it.

### Does it work on ARM / Apple Silicon?

The base images are multi-arch. `pgvector/pgvector:pg16` publishes arm64, so
`docker compose up` works on Apple Silicon without emulation.

---

## SDKs and CLI

### Why does `client.tools` raise `AttributeError`?

`AgentMeshClient` only attaches the `agents` sub-API. `SessionsAPI`,
`WorkflowsAPI`, `MessagesAPI`, `ProvidersAPI`, and `ToolsAPI` are defined but
never assigned. Attach them yourself:

```python
from agentmesh_sdk import AgentMeshClient, ToolsAPI

client.tools = ToolsAPI(client)
```

See [Python SDK](guides/sdk-python.md) and [Examples](guides/examples.md#known-gap-in-this-example).

### Is there a TypeScript SDK on npm?

Not yet — `sdk/typescript/src/` is an empty scaffold. A complete
dependency-free client you can paste into a project is provided in
[TypeScript SDK](guides/sdk-typescript.md).

### Why doesn't `agentmesh agent create` show up in `GET /api/v1/agents`?

Several CLI commands operate on local in-process state and never call the HTTP
API. `agentmesh serve` is the exception. See
[CLI known limitations](guides/cli.md#known-limitations).

---

## Observability

### What does `/metrics` return?

JSON, not Prometheus text format — four gauges plus a timestamp. Scrape it via
`json_exporter`. See [Observability](guides/observability.md#metrics).

### Why does `agentmesh_workflows_active` only go up?

It counts everything `list_executions()` knows about, including completed and
failed runs, which are retained for the process lifetime. It is a "known
executions" gauge, not live concurrency.

### Why do metrics change between requests?

Load balancing across replicas. Each pod reports its own numbers. Aggregate with
`sum()`, or port-forward a single pod when debugging.

---

## Troubleshooting

### `Address already in use` on startup

Something else holds port 8000. `AGENTMESH_SERVER__PORT=8001 agentmesh serve`,
or free the port.

### Messages sent but never received

Check, in order: both sessions registered (`GET /api/v1/sessions`); correct
`session_id` and not `agent_id`; Redis reachable if running multiple replicas;
the receiving queue not full at its 1000-message cap.

### CORS errors from the dashboard

`server.cors_origins` allows `http://localhost:3000` and
`http://localhost:5173`. Add your origin:

```bash
export AGENTMESH_SERVER__CORS_ORIGINS='["https://mesh.example.com"]'
```

### `/health/ready` reports `message_bus: false`

Startup hasn't completed or the bus failed to initialise. Check the logs for a
Redis connection error — the fallback is silent in behaviour but logged.

### Workflow hangs until timeout

Usually a `dag` with a cycle or an edge referencing an unregistered agent, or a
`swarm` with no termination condition. Confirm every agent in `edges` is in
`agents`, and cap runs with `orchestrator.workflow_timeout`.

---

## Contributing

### How do I set up a dev environment?

```bash
pip install -e ".[dev]"
pre-commit install
make test
```

### What are the style rules?

`ruff` and `black`, configured in `pyproject.toml`. `make lint` runs both;
`pre-commit` enforces them on commit.

### Where do I report a security issue?

Follow [SECURITY.md](../SECURITY.md) — do not open a public issue.

---

## Related

- [Quickstart](guides/quickstart.md)
- [Architecture overview](architecture/overview.md)
- [Security architecture](architecture/security.md)
- [Observability](guides/observability.md)
- [Roadmap](roadmap.md)
