# Data Model

All domain entities live in `src/agentmesh/core/models.py` and are Pydantic v2 models. Nothing here is an ORM table — the model layer is the wire format for the REST API, the message bus, and the SDKs alike. Persistence (PostgreSQL + pgvector) is a separate concern handled by `agentmesh.memory`.

## Entity relationship overview

```mermaid
erDiagram
    AgentConfig ||--o{ ToolDefinition : "tools[]"
    AgentConfig ||--o| AgentState : "runtime state by agent_id"
    WorkflowDefinition ||--o{ AgentConfig : "agents[]"
    WorkflowDefinition ||--o{ WorkflowExecution : "produces"
    WorkflowExecution ||--o{ AgentState : "agent_states{}"
    WorkflowExecution ||--o{ SessionInfo : "workflow_execution_id"
    AgentConfig ||--o{ SessionInfo : "agent_id"
    SessionInfo ||--o{ AgentMessage : "session_id"
    AgentMessage ||--o| AgentMessage : "reply_to / correlation_id"
    WorkflowDefinition ||--o{ AgentMessage : "workflow_id"

    AgentConfig {
        string agent_id PK
        string name
        enum role
        string provider
        string model
        enum sandbox_type
        list permissions
    }
    AgentState {
        string agent_id FK
        enum status
        string session_id FK
        int tokens_used
        int tool_calls_count
    }
    ToolDefinition {
        string name PK
        string description
        dict parameters
        list required_permissions
        int timeout
    }
    WorkflowDefinition {
        string workflow_id PK
        string name
        enum topology
        list edges
        int timeout
    }
    WorkflowExecution {
        string execution_id PK
        string workflow_id FK
        enum status
        int current_step
        int total_steps
    }
    SessionInfo {
        string session_id PK
        string agent_id FK
        string workflow_execution_id FK
        string sandbox_id
        int message_count
    }
    AgentMessage {
        string message_id PK
        enum message_type
        enum priority
        string sender_id
        string receiver_id
        string session_id FK
        string workflow_id FK
        string correlation_id
    }
```

## Identifier scheme

Every entity generates a prefixed, collision-resistant ID from `uuid4().hex`:

| Entity | Field | Format | Example |
|--------|-------|--------|---------|
| `AgentConfig` | `agent_id` | `agent-` + 12 hex | `agent-7f3a19c02b41` |
| `AgentMessage` | `message_id` | `msg-` + 16 hex | `msg-4d90e7c1a83b62f5` |
| `WorkflowDefinition` | `workflow_id` | `wf-` + 12 hex | `wf-8c21ab04f7d3` |
| `WorkflowExecution` | `execution_id` | `exec-` + 12 hex | `exec-11c9e0a4bb52` |
| `SessionInfo` | `session_id` | `sess-` + 12 hex | `sess-6b0f4ad91e27` |

IDs are client-overridable — supply your own value on create and it is respected, which makes idempotent registration possible.

## Enumerations

| Enum | Values |
|------|--------|
| `AgentStatus` | `idle`, `running`, `waiting`, `completed`, `failed`, `paused`, `terminated` |
| `AgentRole` | `orchestrator`, `worker`, `reviewer`, `observer` |
| `MessageType` | `task`, `result`, `query`, `response`, `notification`, `heartbeat`, `handoff`, `error` |
| `MessagePriority` | `low`, `normal`, `high`, `critical` |
| `WorkflowTopology` | `sequential`, `parallel`, `dag`, `router`, `swarm` |
| `WorkflowStatus` | `pending`, `running`, `partial`, `completed`, `failed`, `cancelled` |
| `SandboxType` | `docker`, `process`, `kubernetes`, `remote` |

All are `str`-derived enums, so they serialize to their lowercase string value in JSON and accept the same string on input.

## Entities

### ToolDefinition

Describes a capability an agent may invoke. The registry (`agentmesh.tools.ToolRegistry`) holds one per built-in tool and can convert the set to OpenAI function-calling format via `get_openai_tools()`.

| Field | Type | Default | Notes |
|-------|------|---------|-------|
| `name` | `str` | required | Registry key; unique |
| `description` | `str` | required | Shown to the model |
| `parameters` | `dict` | `{}` | JSON Schema object |
| `required_permissions` | `list[str]` | `[]` | Checked against the caller's RBAC permissions |
| `timeout` | `int` | `60` | Seconds |
| `max_retries` | `int` | `1` | |

Built-in tools: `read_file`, `write_file`, `list_files`, `web_fetch`, `execute_python` (timeout 30), `execute_shell` (timeout 60), `send_message`, `get_current_time`, `parse_json`.

### AgentConfig

The declarative definition of an agent. Immutable in spirit — runtime data lives in `AgentState`.

| Field | Type | Default | Notes |
|-------|------|---------|-------|
| `agent_id` | `str` | generated | |
| `name` | `str` | required | Human label; used by the `router` topology to match `route_to` |
| `role` | `AgentRole` | `worker` | |
| `system_prompt` | `str` | `""` | |
| `model` | `str` | `""` | Empty falls back to the provider's `default_model` |
| `provider` | `str` | `"openai"` | Key into `providers:` config |
| `temperature` | `float` | `0.7` | |
| `max_tokens` | `int` | `4096` | |
| `tools` | `list[ToolDefinition]` | `[]` | Composition, not reference |
| `memory_enabled` | `bool` | `true` | |
| `sandbox_type` | `SandboxType` | `docker` | |
| `permissions` | `list[str]` | `[]` | RBAC strings, e.g. `tool:execute` |
| `metadata` | `dict` | `{}` | |

Registered with `WorkflowOrchestrator.register_agent(config)` into `_agent_registry: Dict[str, AgentConfig]` — an in-memory map keyed by `agent_id`, lost on restart.

### AgentState

Mutable runtime counters for one agent. Correlated to `AgentConfig` by `agent_id`; there is no object reference between them.

| Field | Type | Default |
|-------|------|---------|
| `agent_id` | `str` | required |
| `status` | `AgentStatus` | `idle` |
| `current_task` | `str \| None` | `None` |
| `session_id` | `str \| None` | `None` |
| `started_at` | `datetime \| None` | `None` |
| `last_heartbeat` | `datetime \| None` | `None` |
| `tokens_used` | `int` | `0` |
| `tool_calls_count` | `int` | `0` |
| `errors_count` | `int` | `0` |
| `metadata` | `dict` | `{}` |

> Implementation note: `WorkflowExecution.agent_states` is typed `Dict[str, AgentState]`, but the orchestrator populates it with `SessionInfo` objects. Both models are structurally similar enough that Pydantic does not reject it at assignment time. Treat the field as "per-agent runtime record" and check the shape before relying on `tokens_used`.

### WorkflowDefinition

The blueprint. Agents are embedded by value, so a definition is fully self-contained and can be POSTed as one JSON document.

| Field | Type | Default | Notes |
|-------|------|---------|-------|
| `workflow_id` | `str` | generated | |
| `name` | `str` | required | |
| `description` | `str` | `""` | Passed to agents as the task text |
| `topology` | `WorkflowTopology` | `sequential` | |
| `agents` | `list[AgentConfig]` | `[]` | Order is significant for `sequential` and `router` |
| `edges` | `list[dict[str, str]]` | `[]` | `{"from": agent_id, "to": agent_id}`, used by `dag` only |
| `conditions` | `dict[str, str]` | `{}` | Reserved for conditional routing |
| `timeout` | `int` | `3600` | Seconds |
| `auto_retry` | `bool` | `true` | |
| `max_retries` | `int` | `3` | |
| `metadata` | `dict` | `{}` | |

Topology semantics:

| Topology | `agents` interpretation | `edges` used |
|----------|------------------------|:------------:|
| `sequential` | Executed in list order; each step receives `previous_output` | no |
| `parallel` | All dispatched at once, results collected with a 60 s per-agent timeout | no |
| `dag` | Ready when all `from` dependencies have completed | **yes** |
| `router` | `agents[0]` is the router, `agents[1:]` are workers | no |
| `swarm` | Peers; each handles up to 3 messages with a 30 s idle timeout | no |

### WorkflowExecution

One run of a definition.

| Field | Type | Default | Notes |
|-------|------|---------|-------|
| `execution_id` | `str` | generated | |
| `workflow_id` | `str` | required | FK to the definition |
| `status` | `WorkflowStatus` | `pending` | |
| `started_at` / `completed_at` | `datetime \| None` | `None` | |
| `current_step` | `int` | `0` | Maintained by the `sequential` topology |
| `total_steps` | `int` | `0` | Set to `len(workflow.agents)` |
| `results` | `dict[str, Any]` | `{}` | Keyed by `agent_id` |
| `errors` | `list[str]` | `[]` | Stringified exceptions |
| `agent_states` | `dict[str, AgentState]` | `{}` | Keyed by `agent_id` |
| `metadata` | `dict` | `{}` | |

State machine as implemented by `WorkflowOrchestrator.execute()`:

```mermaid
stateDiagram-v2
    [*] --> pending: WorkflowExecution()
    pending --> running: execute() starts
    running --> completed: topology handler returns
    running --> failed: exception -> errors[]
    running --> cancelled: cancel_execution()
    completed --> [*]
    failed --> [*]
    cancelled --> [*]
    note right of running
        partial is defined in the enum
        but not yet produced by the engine
    end note
```

`_active_executions` holds only in-flight runs — the entry is popped in the `finally` block, so `GET /api/v1/workflows/executions/{id}` returns 404 once a run finishes. Capture the response of the execute call if you need the terminal result.

### SessionInfo

A live attachment point on the message bus. Created per agent per execution, and also implicitly by the WebSocket endpoint.

| Field | Type | Default | Notes |
|-------|------|---------|-------|
| `session_id` | `str` | generated | Message bus queue key |
| `agent_id` | `str` | required | Owning agent |
| `workflow_execution_id` | `str \| None` | `None` | FK to the execution |
| `sandbox_id` | `str \| None` | `None` | Bound sandbox, if any |
| `created_at` | `datetime` | now | |
| `last_active` | `datetime` | now | |
| `message_count` | `int` | `0` | |
| `status` | `AgentStatus` | `idle` | Drives peer-discovery filtering |
| `peers` | `list[str]` | `[]` | |
| `metadata` | `dict` | `{}` | |

Only sessions whose `status` is `idle`, `running` or `waiting` are returned by `list_agents()` / `GET /api/v1/sessions/{id}/peers`.

### AgentMessage

The unit of transport. See [message-bus.md](message-bus.md) for routing rules.

| Field | Type | Default | Notes |
|-------|------|---------|-------|
| `message_id` | `str` | generated | |
| `message_type` | `MessageType` | required | |
| `priority` | `MessagePriority` | `normal` | |
| `sender_id` | `str` | required | |
| `receiver_id` | `str \| None` | `None` | `None` ⇒ broadcast |
| `session_id` | `str \| None` | `None` | |
| `workflow_id` | `str \| None` | `None` | |
| `content` | `Any` | required | Any JSON-serializable value |
| `context_summary` | `str \| None` | `None` | Compressed context for handoffs |
| `reply_to` | `str \| None` | `None` | `message_id` being answered |
| `correlation_id` | `str \| None` | `None` | Request/response pairing |
| `ttl` | `int` | `3600` | Seconds |
| `created_at` | `datetime` | now (UTC) | Overwritten by the bus on send |
| `expires_at` | `datetime \| None` | `None` | Computed as `created_at + ttl` |
| `metadata` | `dict` | `{}` | |

Self-referential links:

* `reply_to` — direct parent, useful for threading a conversation.
* `correlation_id` — shared across a whole request/response exchange; `query_agent()` matches on it.

## Lifecycle: definition to result

```mermaid
sequenceDiagram
    participant U as Client
    participant O as WorkflowOrchestrator
    participant B as MessageBus
    participant A as Agent session

    U->>O: execute(WorkflowDefinition)
    O->>O: WorkflowExecution(status=running, total_steps=len(agents))
    loop per AgentConfig
        O->>B: register_session(SessionInfo)
        B-->>O: queue allocated
    end
    O->>B: send(AgentMessage type=task)
    B->>A: deliver
    A->>B: send(AgentMessage type=result)
    B-->>O: receive() -> results[agent_id]
    O->>O: status=completed, completed_at=now
    loop cleanup
        O->>B: unregister_session()
    end
    O-->>U: WorkflowExecution
```

## JSON example

A complete two-agent sequential workflow as accepted by `POST /api/v1/workflows`:

```json
{
  "name": "Content Pipeline",
  "description": "Research a topic then write it up",
  "topology": "sequential",
  "timeout": 1800,
  "agents": [
    {
      "agent_id": "agent-researcher01",
      "name": "Researcher",
      "role": "worker",
      "provider": "openai",
      "model": "gpt-5.6-luna",
      "system_prompt": "You research topics and return structured findings.",
      "temperature": 0.3,
      "tools": [
        {
          "name": "web_fetch",
          "description": "Fetch content from a URL",
          "parameters": {
            "type": "object",
            "properties": {"url": {"type": "string"}},
            "required": ["url"]
          },
          "required_permissions": ["tool:execute"],
          "timeout": 30
        }
      ],
      "sandbox_type": "docker",
      "permissions": ["tool:execute", "message:send"]
    },
    {
      "agent_id": "agent-writer0001",
      "name": "Writer",
      "role": "worker",
      "provider": "anthropic",
      "model": "claude-sonnet-5",
      "system_prompt": "You turn findings into publishable prose.",
      "temperature": 0.7,
      "sandbox_type": "process",
      "permissions": ["message:send"]
    }
  ],
  "edges": [],
  "metadata": {"owner": "content-team"}
}
```

The corresponding DAG variant would set `"topology": "dag"` and add:

```json
"edges": [{"from": "agent-researcher01", "to": "agent-writer0001"}]
```

## Validation and compatibility

* Unknown enum values are rejected with a Pydantic `ValidationError` → FastAPI 422.
* Extra fields are ignored by default (Pydantic v2 `model_config` is unset), so adding fields is backward compatible for clients.
* `datetime` fields serialize to ISO 8601. `created_at` uses `datetime.utcnow()`, which is naive UTC — treat all timestamps as UTC and attach the zone yourself when displaying.
* Use `model_dump()` for dict output and `model_dump_json()` for wire format; the bus uses the latter for its Redis mirror.

## Related

- [Architecture Overview](overview.md)
- [Message Bus](message-bus.md)
- [Security](security.md)
- [API Reference](../api/reference.md)
