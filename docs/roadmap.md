# Roadmap

What is shipped, what is missing, and what comes next. Every item here is
derived from the current code — nothing aspirational without a concrete gap
behind it.

Legend: **Shipped** · **Partial** — works but incomplete · **Planned** — not
started.

---

## Current state at a glance

| Area | Status | Summary |
| --- | --- | --- |
| Core models | Shipped | Pydantic v2 schemas, 7 enums, prefixed IDs |
| Orchestrator | Shipped | All five topologies implemented |
| Message bus | Partial | Routing solid; persistence unbounded, in-process only |
| Providers | Shipped | 11 registered backends behind one interface |
| Tools | Partial | 9 built-ins; sandbox not enforced by default |
| REST API | Partial | Full CRUD surface; one inconsistent signature |
| WebSocket | Partial | Works; no authentication |
| Security | Partial | Primitives complete; principal resolution stubbed |
| Python SDK | Partial | Only `agents` wired to the client |
| TypeScript SDK | Planned | Empty scaffold |
| CLI | Partial | Several commands are local-only |
| Observability | Partial | Four gauges as JSON; partial tracing |
| Docker / Compose | Shipped | Multi-stage image, four-service stack |
| Kubernetes | Shipped | Raw manifests for API, dashboard, Postgres, Redis |
| Helm | Shipped | Chart v2 with templates and values |
| Terraform | Shipped | Kubernetes provider module |
| Docs | Shipped | Architecture, API, guides, deployment |

---

## Near term

Work that closes correctness or safety gaps in what already exists. These should
land before any public deployment.

### Security

**Wire `get_token_payload` to real verification.** *(highest priority)*

Today the dependency is a stub returning an admin `TokenPayload`, so every
request — authenticated or not — is treated as an administrator. `verify_token`,
`verify_api_key`, `check_permission`, and `require_permission` are all
implemented; they are simply not reached.

Planned:
- Resolve the principal from the `Authorization: Bearer` header, falling back to
  the `X-API-Key` header.
- Return `401` when neither is present or valid, rather than defaulting to admin.
- Apply `require_permission` to every mutating `/api/v1/*` route.
- Add a `security.auth.enabled` switch so local development can opt out
  explicitly and loudly, instead of implicitly.

**Authenticate the WebSocket endpoint.**

`/ws/{session_id}` currently accepts any connection and auto-registers
`ws-{session_id}`. Planned: accept a token as a query parameter or subprotocol,
verify it before `accept()`, and reject with a close code on failure. Until
then, restrict the path at the ingress.

**Enforce the sandbox for code-execution tools.**

`execute_shell` and `execute_python` run in the API process unless a sandbox is
configured. Planned: make `sandbox.default_runtime` authoritative for these two
tools, refuse to run them when the configured runtime is unavailable rather than
silently degrading, and add an allowlist so operators can disable them entirely.

**Persist the audit trail.**

`AuditLogger` keeps records in memory: lost on restart, not shared across
replicas, unusable for compliance. Planned: a PostgreSQL-backed writer with a
retention policy, keeping the in-memory implementation as the default for
single-process development.

**Per-tenant rate limiting.**

`RateLimiter`'s 60-second window is per-process, so N replicas multiply the
effective limit N-fold. Planned: a Redis-backed counter keyed by principal so
the configured `requests_per_minute` means the same thing at any replica count.

### API

**Normalise the handoff signature.**

`POST /api/v1/messages/handoff` takes `from_session`, `to_session`, and
`context_summary` as query parameters while `content` is the body — inconsistent
with every other route and a reliable source of 422s. Planned: accept a single
JSON body, keeping the query form working for one minor version.

**Split `api/__init__.py` into routers.**

All routes live in one module. Planned: an `api/routes/` package split by
resource (`agents`, `sessions`, `workflows`, `messages`, `providers`, `tools`,
`audit`, `health`) plus an `api/deps.py` for shared dependencies. No URL
changes.

**Consistent error envelope.**

Planned: one shape for every error — `{"error": {"code", "message", "details"}}`
— with stable machine-readable codes, replacing bare `HTTPException` details.

**Pagination.**

List endpoints return everything. Planned: `limit`/`offset` with a `total` in
the response, applied uniformly to agents, sessions, executions, and audit.

### Core

**Fix `WorkflowExecution.agent_states`.**

Annotated `Dict[str, AgentState]` but populated with `SessionInfo`. Planned:
correct the annotation to match reality, or populate genuine `AgentState`
values — whichever preserves the more useful information for consumers.

**Bound the message store.**

The persistence store has no eviction, so `agentmesh_messages_stored` grows
until the pod dies. Planned: honour `message_bus.default_ttl` (3600s) with
periodic eviction, plus a hard `max_stored_messages` cap that drops oldest
first.

**Shared agent registry.**

`orchestrator._agent_registry` is per-process, so an agent created on one
replica is invisible to the others and gone on restart. Planned: back it with
PostgreSQL so `POST /api/v1/agents` is durable and cluster-wide.

---

## Mid term

### SDK

**Attach the remaining sub-APIs to `AgentMeshClient`.**

`SessionsAPI`, `WorkflowsAPI`, `MessagesAPI`, `ProvidersAPI`, and `ToolsAPI` are
all implemented but never assigned in `__init__`, which is why
`examples/sdk_usage.py` breaks partway through. This is a handful of lines and
should ship with the near-term work.

Planned surface:

```python
client.agents      # shipped
client.sessions    # planned
client.workflows   # planned
client.messages    # planned
client.providers   # planned
client.tools       # planned
```

**Typed responses.** Return Pydantic models mirroring `agentmesh.core.models`
instead of raw dicts, so `agent.agent_id` works and typos fail at type-check
time.

**Retries and backoff.** Configurable retry on connection errors and 5xx, with
exponential backoff and jitter; never retry non-idempotent calls by default.

**A real TypeScript package.** `sdk/typescript/src/` is empty. Planned: publish
the client currently documented inline in
[TypeScript SDK](guides/sdk-typescript.md) as a proper package with generated
types, ESM + CJS builds, and a WebSocket helper with reconnection.

**Generated OpenAPI clients.** FastAPI already serves a schema; wire it into CI
so the schema is committed and clients can be generated for other languages.

### CLI

**Make commands talk to the server.** `agent create`, `agent list`, `workflow
run`, `workflow status`, `message send`, and `peers list` operate on local
in-process state, which surprises anyone who ran `agentmesh serve` first.
Planned: route them through the SDK against `--server` (default
`http://localhost:8000`), with `--local` preserving today's behaviour.

**Profiles.** `~/.agentmesh/config.toml` holding named server/credential
profiles, selected with `--profile`.

**Output formats.** `--output json|yaml|table` for scripting.

### Observability

**Prometheus text exposition.** `/metrics` returns JSON, which stock Prometheus
cannot parse without `json_exporter`. Planned: `prometheus_client` with proper
`Gauge`/`Counter`/`Histogram` types on the reserved port
`monitoring.prometheus.port: 9090`, keeping the JSON payload at a separate path
for the dashboard.

**Metrics worth adding:**

| Metric | Type | Why |
| --- | --- | --- |
| `agentmesh_workflow_duration_seconds` | histogram | Execution latency by topology |
| `agentmesh_workflow_executions_total` | counter | Throughput by status |
| `agentmesh_messages_sent_total` | counter | By `message_type` and priority |
| `agentmesh_message_queue_depth` | gauge | Per session — catches slow consumers before the 1000 cap |
| `agentmesh_provider_requests_total` | counter | By provider and model |
| `agentmesh_provider_tokens_total` | counter | Cost attribution |
| `agentmesh_tool_executions_total` | counter | By tool name and outcome |
| `agentmesh_http_request_duration_seconds` | histogram | Standard API latency |

Note that `agentmesh_workflows_active` should become genuine live concurrency
once execution history moves out of the in-memory list.

**Complete the tracing spans.** Configuration exists (`otlp`, `:4317`) but
coverage is partial. Planned: spans for `workflow.execute`, `agent.run`,
`provider.chat`, `tool.execute`, and `message.handoff`, using the attribute
names already fixed in
[Observability](guides/observability.md#span-model), with trace context
propagated through bus messages so a handoff keeps one trace.

**Grafana dashboard as code.** Ship the four starter panels as a provisioned
JSON dashboard.

### Deployment

**`ServiceMonitor` and `PrometheusRule` templates** in the chart, gated on
`serviceMonitor.enabled`, once text-format metrics land.

**`PodDisruptionBudget` and `NetworkPolicy`** templates — default-deny egress
except LLM endpoints, Postgres, and Redis.

**External secrets.** Support `existingSecret` everywhere a credential is
templated, so operators can use External Secrets Operator or Vault instead of
values.

**Terraform module registry layout.** Split the current module into
`modules/cluster`, `modules/agentmesh`, and per-environment roots.

---

## Longer term

**Durable workflow state.** Executions live in memory, so a restart mid-run
loses everything. A checkpointed execution log would allow resuming after a
crash and give `partial` results a durable home.

**Human-in-the-loop.** `WorkflowStatus` already has `pending` and the agent
model has `paused`; a first-class approval step would let a workflow suspend
awaiting a decision and resume from an API call.

**Cost controls.** Per-workflow and per-tenant token budgets, with enforcement
at the provider layer and reporting through the metrics above.

**Multi-tenancy.** Namespaced agents, sessions, and audit records with tenant
scoping in RBAC, so one deployment can safely serve several teams.

**Agent memory.** `memory.vector_store` with `pgvector` and
`embedding_dim: 1536` is configured but under-used. Planned: retrieval-augmented
context, summarisation at `summarize_threshold: 64000`, and cross-session
context sharing bounded by `max_shared_context_tokens: 8000`.

**Tool plugins.** A registration API for third-party tools with declared
permissions, so extending the 9 built-ins doesn't mean forking.

**Dashboard depth.** Live workflow topology visualisation, message-flow
inspection, and audit search in the React app.

---

## Versioning

Semantic versioning. Currently `1.0.0` in `pyproject.toml`,
`deploy/helm/Chart.yaml` (`version` and `appVersion`), and `config/default.yaml`
(`app.version`) — keep all four in step when releasing.

- **Patch** — fixes with no API change.
- **Minor** — additive endpoints, config keys, chart values. The handoff
  signature change ships here with the old form deprecated but working.
- **Major** — breaking changes to REST paths, model field names, or config
  structure.

Chart `version` tracks packaging changes independently of `appVersion`, which
tracks the application.

---

## Contributing to the roadmap

Items become work by way of an issue that states the gap, the affected files,
and the observable behaviour change. Near-term items are the best entry points —
most are small, well-bounded, and have their exact location named above. See
[CONTRIBUTING.md](../CONTRIBUTING.md).

---

## Related

- [FAQ](faq.md) — the same gaps from a user's perspective
- [Security architecture](architecture/security.md) — hardening checklist
- [Observability](guides/observability.md) — what is measurable today
- [CHANGELOG.md](../CHANGELOG.md) — what has actually shipped
