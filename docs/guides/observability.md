# Observability

AgentMesh exposes three signal types: **metrics** over HTTP, **structured logs**
via `structlog`, and **traces** via OTLP. Health probes are separate endpoints
so that Kubernetes liveness/readiness never depends on the metrics path.

```mermaid
flowchart LR
    subgraph AgentMesh["AgentMesh API pod"]
        API["FastAPI app"]
        BUS["MessageBus"]
        ORCH["WorkflowOrchestrator"]
        LOG["structlog"]
    end

    API -->|"GET /metrics"| PROM["Prometheus"]
    API -->|"GET /health, /health/ready"| K8S["kubelet probes"]
    LOG -->|"stdout JSON"| COLL["Log collector<br/>(Fluent Bit / Vector)"]
    API -->|"OTLP gRPC :4317"| OTEL["OTel Collector"]

    BUS --> API
    ORCH --> API
    PROM --> GRAF["Grafana"]
    COLL --> LOKI["Loki / Elasticsearch"]
    OTEL --> TEMPO["Tempo / Jaeger"]
```

---

## Health checks

Two endpoints, both unauthenticated, both cheap.

### `GET /health`

Liveness. Returns as long as the process is up.

```json
{
  "status": "healthy",
  "version": "1.0.0",
  "timestamp": "2026-08-10T09:14:22.481Z"
}
```

### `GET /health/ready`

Readiness. Reports whether the message bus and orchestrator have finished
initialising during the lifespan startup hook.

```json
{
  "status": "ready",
  "message_bus": true,
  "orchestrator": true
}
```

Use `/health` for `livenessProbe` and `/health/ready` for `readinessProbe`. A
pod that is alive but not ready must not receive traffic — the API will 503 on
most `/api/v1/*` routes before the bus exists.

```yaml
livenessProbe:
  httpGet:
    path: /health
    port: http
  initialDelaySeconds: 20
  periodSeconds: 15
  timeoutSeconds: 5
  failureThreshold: 3
readinessProbe:
  httpGet:
    path: /health/ready
    port: http
  initialDelaySeconds: 10
  periodSeconds: 10
  timeoutSeconds: 3
  failureThreshold: 3
```

The `health_check` block in `config/default.yaml` (`interval: 30`,
`timeout: 10`) governs AgentMesh's *internal* component checks, not the
Kubernetes probes above. Configure probe timing in the Helm values.

---

## Metrics

### The `/metrics` endpoint

`GET /metrics` is served by the API on the main port (`8000`) and currently
returns **JSON**, not Prometheus text exposition format:

```json
{
  "agentmesh_sessions_active": 12,
  "agentmesh_agents_registered": 7,
  "agentmesh_workflows_active": 2,
  "agentmesh_messages_stored": 3481,
  "timestamp": "2026-08-10T09:14:22.481Z"
}
```

| Metric | Type | Source | Meaning |
| --- | --- | --- | --- |
| `agentmesh_sessions_active` | gauge | `MessageBus.active_sessions` | Sessions currently registered on the bus (each owns an `asyncio.Queue`, `maxsize=1000`) |
| `agentmesh_agents_registered` | gauge | `len(orchestrator._agent_registry)` | Agent configs registered with the orchestrator in this process |
| `agentmesh_workflows_active` | gauge | `len(orchestrator.list_executions())` | Executions tracked in memory, **including terminal ones** — see caveat below |
| `agentmesh_messages_stored` | gauge | `MessageBus.stored_messages` | Messages held in the persistence store |

All four fall back to `0` when the corresponding component is `None` (i.e.
before startup completes), so scraping a not-yet-ready pod yields zeros rather
than a 500.

> [!WARNING]
> **These gauges are per-process and in-memory.** With `replicaCount: 3` each
> replica reports only its own sessions, agents, and executions. Sum with
> `sum(agentmesh_sessions_active)` in PromQL; never treat a single scrape as a
> cluster-wide figure. Restarting a pod resets every gauge to zero.

> [!NOTE]
> `agentmesh_workflows_active` counts *all* executions returned by
> `list_executions()`, which retains completed and failed runs for the lifetime
> of the process. It is a "known executions" gauge, not a live-concurrency
> gauge, and it grows monotonically until restart. Treat sustained growth as
> expected, and derive real concurrency from your own instrumentation or from
> `WorkflowExecution.status` via `GET /api/v1/workflows/executions`.

### Scraping with Prometheus

Because the payload is JSON, a stock Prometheus scrape of `/metrics` will fail
to parse. Two supported approaches:

**A. `json_exporter` sidecar / standalone** (recommended today)

`json_exporter` config:

```yaml
modules:
  agentmesh:
    metrics:
      - name: agentmesh_sessions_active
        path: '{ .agentmesh_sessions_active }'
        help: "Sessions currently registered on the message bus"
      - name: agentmesh_agents_registered
        path: '{ .agentmesh_agents_registered }'
        help: "Agent configs registered with the orchestrator"
      - name: agentmesh_workflows_active
        path: '{ .agentmesh_workflows_active }'
        help: "Workflow executions known to this process"
      - name: agentmesh_messages_stored
        path: '{ .agentmesh_messages_stored }'
        help: "Messages retained in the persistence store"
```

Prometheus job:

```yaml
scrape_configs:
  - job_name: agentmesh
    metrics_path: /probe
    params:
      module: [agentmesh]
    static_configs:
      - targets:
          - http://agentmesh-api:8000/metrics
    relabel_configs:
      - source_labels: [__address__]
        target_label: __param_target
      - source_labels: [__param_target]
        target_label: instance
      - target_label: __address__
        replacement: json-exporter:7979
```

**B. Kubernetes service discovery + annotations**

If you later switch `/metrics` to text exposition (see
[roadmap](../roadmap.md#observability)), plain pod annotations suffice:

```yaml
podAnnotations:
  prometheus.io/scrape: "true"
  prometheus.io/port: "8000"
  prometheus.io/path: "/metrics"
```

Set these under `podAnnotations` in `deploy/helm/values.yaml`.

### The `monitoring.prometheus.port` setting

```yaml
monitoring:
  prometheus:
    enabled: true
    port: 9090
```

This reserves **9090** for a dedicated Prometheus exporter listener. The
JSON `/metrics` route described above is served on the main API port (8000)
regardless of this setting; port 9090 is where a native exporter will bind once
enabled. If you expose it, add a second container port and a matching
`ServiceMonitor` target.

### Useful PromQL

```promql
# Cluster-wide active sessions
sum(agentmesh_sessions_active)

# Per-pod session skew — high variance means uneven load balancing
max(agentmesh_sessions_active) - min(agentmesh_sessions_active)

# Message store growth rate (messages/sec) — watch for unbounded retention
rate(agentmesh_messages_stored[5m])

# Replicas currently reporting
count(up{job="agentmesh"} == 1)
```

### Suggested alerts

```yaml
groups:
  - name: agentmesh
    rules:
      - alert: AgentMeshDown
        expr: up{job="agentmesh"} == 0
        for: 2m
        labels:
          severity: critical
        annotations:
          summary: "AgentMesh replica {{ $labels.instance }} is not scrapeable"

      - alert: AgentMeshMessageStoreGrowth
        expr: rate(agentmesh_messages_stored[15m]) > 50
        for: 30m
        labels:
          severity: warning
        annotations:
          summary: "Message store growing >50 msg/s for 30m"
          description: >-
            The in-memory persistence store has no eviction policy. Sustained
            growth will exhaust pod memory. Check for a stuck consumer.

      - alert: AgentMeshSessionSkew
        expr: >-
          max(agentmesh_sessions_active) - min(agentmesh_sessions_active) > 50
        for: 10m
        labels:
          severity: warning
        annotations:
          summary: "Uneven session distribution across replicas"

      - alert: AgentMeshNotReady
        expr: kube_pod_container_status_ready{container="api",namespace="agentmesh"} == 0
        for: 5m
        labels:
          severity: critical
        annotations:
          summary: "AgentMesh pod stuck not-ready for 5m"
```

---

## Logging

### Format

The application logs through [`structlog`](https://www.structlog.org/). Records
go to **stdout**, which is the correct sink for containers — do not configure
file logging in Kubernetes.

Level comes from `app.log_level` in `config/default.yaml`, overridable with:

```bash
export AGENTMESH_APP__LOG_LEVEL=DEBUG
```

or in Helm:

```yaml
config:
  logLevel: DEBUG
```

Valid values: `DEBUG`, `INFO`, `WARNING`, `ERROR`, `CRITICAL`. Default `INFO`.

### What gets logged

| Event area | Emitted by | Typical keys |
| --- | --- | --- |
| Application lifespan | `agentmesh.api` | `event`, `version` |
| Session register/unregister | `agentmesh.message_bus` | `session_id`, `agent_id` |
| Message routing | `agentmesh.message_bus` | `message_id`, `from_session`, `to_session`, `message_type` |
| Workflow execution | `agentmesh.orchestrator` | `execution_id`, `workflow_id`, `topology`, `status` |
| Tool invocation | `agentmesh.tools` | `tool_name`, `duration_ms` |
| Auth failures | `agentmesh.security` | `reason`, `principal` |
| WebSocket connect/disconnect | `agentmesh.api` | `session_id` |

### Correlating logs with requests

`message_id`, `session_id`, and `execution_id` are the join keys. A single
handoff produces log lines on both the sending and receiving side sharing the
same `message_id`; a `query_agent` round trip shares a `correlation_id`.

Example Loki query following one execution end to end:

```logql
{app="agentmesh"} | json | execution_id = "exec-9f2a41c8"
```

And one message across replicas:

```logql
{app="agentmesh"} | json | message_id = "msg-3f1c88ad"
```

### Log hygiene

- **Never log LLM prompt or completion bodies at `INFO`.** They routinely
  contain customer data. Use `DEBUG` locally only.
- Provider API keys are read from the environment and must not appear in
  config dumps. If you add a "print effective config" helper, redact every key
  matching `*_API_KEY`, `*secret*`, `*token*`, `*password*`.
- The audit trail is a separate concern from logs — see below.

---

## Audit trail

`AuditLogger` in `agentmesh.security` records security-relevant actions and is
queryable over HTTP:

```bash
curl -s http://localhost:8000/api/v1/audit | jq
```

Controlled by:

```yaml
security:
  audit:
    enabled: true
    log_all_tool_calls: true
```

`log_all_tool_calls: true` means every tool invocation — including
`execute_shell` and `execute_python` — produces an audit record. Keep it on in
production; it is the only trail of what agents actually ran.

> [!IMPORTANT]
> Audit records are held in process memory alongside the application. They are
> lost on restart and are **not** replicated across replicas. For compliance
> retention, ship them to durable storage: scrape `/api/v1/audit` periodically,
> or forward the corresponding structlog events to your SIEM. Persisting the
> audit log to PostgreSQL is on the [roadmap](../roadmap.md#security).

See [Security architecture](../architecture/security.md#audit-logging) for the
record schema.

---

## Tracing

### Configuration

```yaml
monitoring:
  tracing:
    enabled: true
    exporter: "otlp"
    endpoint: "http://localhost:4317"
```

`4317` is the OTLP **gRPC** port. Point it at your collector:

```bash
export AGENTMESH_MONITORING__TRACING__ENDPOINT=http://otel-collector.observability:4317
```

In Helm, set it as an extra env var on the API deployment.

### Collector configuration

Minimal OTel Collector pipeline that fans traces out to Tempo and metrics to
Prometheus:

```yaml
receivers:
  otlp:
    protocols:
      grpc:
        endpoint: 0.0.0.0:4317
      http:
        endpoint: 0.0.0.0:4318

processors:
  batch:
    timeout: 5s
    send_batch_size: 1024
  memory_limiter:
    check_interval: 1s
    limit_percentage: 80
    spike_limit_percentage: 25

exporters:
  otlp/tempo:
    endpoint: tempo:4317
    tls:
      insecure: true
  debug:
    verbosity: basic

service:
  pipelines:
    traces:
      receivers: [otlp]
      processors: [memory_limiter, batch]
      exporters: [otlp/tempo]
```

### Span model

Multi-agent work is naturally a tree, and that is how it should be traced:

```text
workflow.execute                    execution_id, workflow_id, topology
├── agent.run                       agent_id, provider, model
│   ├── provider.chat               provider, model, tokens_in, tokens_out
│   └── tool.execute                tool_name
├── agent.run
│   └── provider.chat
└── message.handoff                 message_id, from_session, to_session
```

Recommended span attributes, aligned with the field names used elsewhere in the
codebase so that traces, logs, and metrics share vocabulary:

| Attribute | Applies to | Example |
| --- | --- | --- |
| `agentmesh.execution_id` | workflow spans | `exec-9f2a41c8` |
| `agentmesh.workflow_id` | workflow spans | `wf-1b7d0e33` |
| `agentmesh.topology` | workflow spans | `dag` |
| `agentmesh.agent_id` | agent spans | `agent-4d5e6f10` |
| `agentmesh.session_id` | agent / message spans | `sess-aa19c2f4` |
| `agentmesh.message_id` | message spans | `msg-3f1c88ad` |
| `agentmesh.provider` | provider spans | `anthropic` |
| `agentmesh.tool_name` | tool spans | `execute_python` |

> [!NOTE]
> Tracing is configured but instrumentation coverage is still partial — the
> HTTP layer is the most complete, while orchestrator and message-bus spans are
> being filled in. Track progress on the
> [roadmap](../roadmap.md#observability).

---

## Dashboard starter

Four panels cover day-to-day operation:

1. **Sessions** — `sum(agentmesh_sessions_active)` as a stat, plus a per-pod
   time series to spot skew.
2. **Workflow executions known** — `sum(agentmesh_workflows_active)`, annotated
   with pod restarts so the resets are explicable.
3. **Message store** — `sum(agentmesh_messages_stored)` and
   `rate(agentmesh_messages_stored[5m])` on a dual axis. The rate panel is the
   early-warning signal for the missing eviction policy.
4. **Availability** — `up{job="agentmesh"}` and the readiness gauge from
   `kube_pod_container_status_ready`.

Overlay the log panel with the LogQL filter `{app="agentmesh"} | json | level =
"error"` so a spike in any gauge can be explained without switching tools.

---

## Local observability stack

`deploy/docker/docker-compose.yml` ships Postgres, Redis, the API, and the
dashboard. To add Prometheus and Grafana locally, create an override file:

```yaml
# docker-compose.observability.yml
services:
  prometheus:
    image: prom/prometheus:latest
    ports:
      - "9091:9090"
    volumes:
      - ./prometheus.yml:/etc/prometheus/prometheus.yml:ro
    depends_on:
      - api

  json-exporter:
    image: prometheuscommunity/json-exporter:latest
    ports:
      - "7979:7979"
    volumes:
      - ./json-exporter.yml:/config.yml:ro
    command: ["--config.file=/config.yml"]

  grafana:
    image: grafana/grafana:latest
    ports:
      - "3001:3000"
    environment:
      GF_SECURITY_ADMIN_PASSWORD: admin
      GF_AUTH_ANONYMOUS_ENABLED: "true"
    depends_on:
      - prometheus
```

Run both files together:

```bash
docker compose \
  -f deploy/docker/docker-compose.yml \
  -f deploy/docker/docker-compose.observability.yml \
  up -d
```

Host port `9091` avoids colliding with the `monitoring.prometheus.port: 9090`
reserved inside the API container.

---

## Troubleshooting

| Symptom | Likely cause | Check |
| --- | --- | --- |
| All gauges are `0` on a live pod | Startup lifespan hasn't finished; bus/orchestrator still `None` | `GET /health/ready` — expect `message_bus: true` |
| Prometheus reports `invalid metric type` | Scraping JSON `/metrics` directly | Route through `json_exporter` |
| `agentmesh_sessions_active` never drops | Sessions not unregistered on disconnect | Look for `unregister_session` in logs after each WS close |
| `agentmesh_messages_stored` climbs forever | No eviction in the persistence store | Expected today; alert on the rate and restart or cap retention |
| Metrics differ between curls | You're hitting different replicas through the Service | Port-forward one pod: `kubectl port-forward pod/<name> 8000:8000` |
| No traces in Tempo | Collector unreachable or tracing disabled | `AGENTMESH_MONITORING__TRACING__ENABLED=true` and verify `:4317` is reachable from the pod |
| Audit log empty after restart | Records are in-memory only | Ship `/api/v1/audit` to durable storage |

---

## Related

- [Security architecture](../architecture/security.md) — audit records and auth events
- [Message bus architecture](../architecture/message-bus.md) — what the session and message gauges measure
- [Kubernetes deployment](../deployment/kubernetes.md) — probes and resource limits
- [Helm deployment](../deployment/helm.md) — `podAnnotations`, `config.logLevel`
- [FAQ](../faq.md)
