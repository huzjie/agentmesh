# Message Bus Architecture

The message bus (`src/agentmesh/message_bus/__init__.py`) is the communication backbone of AgentMesh. Every agent-to-agent interaction — task dispatch, result return, peer discovery, handoff, query/response — travels through it.

## Design Goals

| Goal | How it is met |
|------|---------------|
| Cross-session collaboration | Sessions are first-class; any session can address any other session by ID |
| Zero-dependency development | Falls back to an in-process implementation when Redis is unavailable |
| Horizontal scale | Optional Redis pub/sub mirror lets multiple API replicas observe the same traffic |
| Backpressure safety | Per-session bounded queue (`maxsize=1000`); overflow is logged, never blocks the sender |
| Auditability | Every message is retained in a message store and retrievable by `message_id` |

## Component Layout

```mermaid
graph TB
    subgraph Producers
        ORC[WorkflowOrchestrator]
        API[REST POST /api/v1/messages]
        WS[WebSocket /ws/session_id]
        SDK[Python SDK / CLI]
    end

    subgraph MessageBus["MessageBus (singleton)"]
        SESS[("_sessions<br/>Dict[session_id, SessionInfo]")]
        ROUTE{{"send() router<br/>receiver_id set?"}}
        QUEUES[("_message_queues<br/>Dict[session_id, asyncio.Queue(1000)]")]
        STORE[("_message_store<br/>Dict[message_id, AgentMessage]")]
    end

    subgraph Backend
        REDIS[("Redis pub/sub<br/>channel: agentmesh:messages")]
        MEM[("In-memory fallback")]
    end

    subgraph Consumers
        RECV["receive(session_id, timeout)"]
        STREAM["receive_stream(session_id)"]
    end

    ORC --> ROUTE
    API --> ROUTE
    WS --> ROUTE
    SDK --> ROUTE
    ROUTE -->|point-to-point| QUEUES
    ROUTE -->|broadcast to all but sender| QUEUES
    ROUTE --> STORE
    ROUTE -.mirror.-> REDIS
    REDIS -.fallback on error.-> MEM
    SESS --- QUEUES
    QUEUES --> RECV
    QUEUES --> STREAM
```

## 1. Broker

`MessageBus` is the broker. It is created as a process-wide singleton through `get_message_bus()` and started during the FastAPI lifespan hook.

```python
from agentmesh.message_bus import get_message_bus, init_message_bus

bus = await init_message_bus()   # get_message_bus() + await bus.start()
```

### Lifecycle

| Method | Behaviour |
|--------|-----------|
| `start()` | Idempotent. Sets `_running = True`, attempts a Redis connection (`redis.asyncio.from_url` + `ping`). On `ImportError` or connection failure the backend silently degrades to `memory` and logs a warning. |
| `stop()` | Sets `_running = False` and closes the Redis client. |
| `register_session(session)` | Adds the `SessionInfo` to `_sessions` and allocates an `asyncio.Queue(maxsize=1000)` under the lock. |
| `unregister_session(session_id)` | Removes both the session record and its queue. Undelivered messages in that queue are dropped. |

`send()` raises `MessageBusError` (`code = MESSAGE_BUS_ERROR`) if the bus is not running, so `start()` must precede any traffic.

### Backend selection

The backend is chosen from `message_bus.backend` in `config/default.yaml` (default `redis`). Degradation is one-way and automatic:

```mermaid
stateDiagram-v2
    [*] --> Configured: backend = "redis"
    Configured --> RedisActive: from_url() + ping() OK
    Configured --> MemoryOnly: ImportError / connection error
    RedisActive --> MemoryOnly: never (publish errors are logged only)
    MemoryOnly --> [*]
    RedisActive --> [*]
```

Note that even when Redis is active, **delivery always happens through the local in-process queues**. Redis is used as a publish-only mirror (`_redis.publish(...)`) for observability and future fan-out; a publish failure is caught and logged and never fails the `send()` call.

## 2. Router

Routing is decided entirely by `AgentMessage.receiver_id`:

```mermaid
flowchart TD
    A[send message] --> B[stamp created_at]
    B --> C[ttl = message.ttl or config.message_bus.default_ttl]
    C --> D[expires_at = created_at + ttl]
    D --> E[store in _message_store]
    E --> F{receiver_id present?}
    F -->|yes| G[_deliver_to_session receiver_id]
    F -->|no| H[for each session != sender_id]
    H --> I[_deliver_to_session sid]
    G --> J[publish to Redis mirror]
    I --> J
    J --> K[return message_id]
```

* **Point-to-point** — `receiver_id` is set, one queue receives the message.
* **Broadcast** — `receiver_id is None`, every registered session except the sender receives it.
* **Unknown recipient** — `_deliver_to_session` looks the queue up with `.get()`; a missing session is a no-op. Messages to non-existent sessions are stored but never delivered.
* **Full queue** — `queue.put_nowait` raising `asyncio.QueueFull` is caught and logged as `message_queue_full`. The message is dropped for that recipient only.

Priority (`MessagePriority.LOW|NORMAL|HIGH|CRITICAL`) is carried on the message and used by `handoff()` (which always sends `HIGH`), but the current queue is FIFO — priority is metadata for consumers and future scheduling, not a queue ordering key.

## 3. Persistence

Two layers:

| Layer | Location | Scope | Retention |
|-------|----------|-------|-----------|
| Message store | `_message_store: Dict[str, AgentMessage]` | Process-local | Process lifetime; exposed via `get_message(message_id)` and the `agentmesh_messages_stored` metric |
| Redis mirror | Channel `{redis.channel_prefix}:messages` (default `agentmesh:messages`) | Cluster-wide | Pub/sub — delivered to live subscribers only |

Each message carries its own expiry contract:

* `ttl` — seconds, defaults to `message_bus.default_ttl` (3600).
* `expires_at` — computed at send time as `created_at + ttl`.

`expires_at` is populated for consumers to enforce; the bus itself does not currently run an eviction sweep, so a long-lived process grows `_message_store` monotonically. For production deployments, keep API pods on a rolling restart schedule or front the bus with the Redis-backed store described in [roadmap](../roadmap.md).

Serialization on the wire is `AgentMessage.model_dump_json()` — the Pydantic v2 JSON form, which is exactly the schema documented in [data-model.md](data-model.md).

## 4. Protocol

### Message envelope

Every frame is an `AgentMessage` (`agentmesh.core.models`):

| Field | Type | Notes |
|-------|------|-------|
| `message_id` | `str` | Auto `msg-<16 hex>` |
| `message_type` | `MessageType` | `task`, `result`, `query`, `response`, `notification`, `heartbeat`, `handoff`, `error` |
| `priority` | `MessagePriority` | `low`, `normal`, `high`, `critical` (default `normal`) |
| `sender_id` | `str` | Required |
| `receiver_id` | `str \| None` | `None` = broadcast |
| `session_id` | `str \| None` | Originating session |
| `workflow_id` | `str \| None` | Owning workflow |
| `content` | `Any` | Free-form payload |
| `context_summary` | `str \| None` | Compressed context for handoffs |
| `reply_to` | `str \| None` | `message_id` being answered |
| `correlation_id` | `str \| None` | Ties a query to its response |
| `ttl` | `int` | Seconds, default 3600 |
| `created_at` / `expires_at` | `datetime` | Stamped by the bus on send |
| `metadata` | `dict` | Free-form |

### Peer discovery — ListAgents

```python
peers = await bus.list_agents(session_id)
```

Returns every session **except the caller** whose `status` is `IDLE`, `RUNNING` or `WAITING`. Sessions in `COMPLETED`, `FAILED`, `PAUSED` or `TERMINATED` are filtered out. Exposed over HTTP as `GET /api/v1/sessions/{session_id}/peers`.

### Handoff

The core cross-session primitive. Delegates work and the context needed to continue it.

```mermaid
sequenceDiagram
    participant A as Session A
    participant BUS as MessageBus
    participant B as Session B

    A->>BUS: list_agents(A) — discover peers
    BUS-->>A: [SessionInfo(B), ...]
    A->>BUS: handoff(A, B, content, context_summary)
    Note over BUS: builds AgentMessage<br/>type=handoff, priority=high<br/>correlation_id=uuid4()
    BUS->>B: queue.put_nowait(msg)
    BUS-->>A: AgentMessage (for tracking)
    B->>BUS: receive(B, timeout)
    BUS-->>B: handoff message
    B->>BUS: send(result, receiver_id=A, reply_to=msg.message_id)
    BUS->>A: result
```

HTTP equivalent: `POST /api/v1/messages/handoff` with `from_session`, `to_session`, `content`, `context_summary`.

### Query / response

`query_agent()` implements request-reply on top of the same primitives:

```mermaid
sequenceDiagram
    participant A as Requester
    participant BUS as MessageBus
    participant B as Responder

    A->>BUS: query_agent(A, B, "what is the schema?", timeout=60)
    Note over BUS: correlation_id = uuid4()<br/>type=query
    BUS->>B: query message
    B->>BUS: send(type=response, correlation_id=same, receiver_id=A)
    loop poll until deadline
        A->>BUS: receive(A, timeout=1.0)
    end
    BUS-->>A: matching response (or None on timeout)
```

The matcher requires **both** `correlation_id` equality and `message_type == RESPONSE`. Any other message pulled off A's queue during the poll loop is consumed and discarded — do not mix `query_agent()` with a concurrent `receive()` loop on the same session.

### Consumption modes

| Mode | Signature | Semantics |
|------|-----------|-----------|
| Pull with timeout | `await bus.receive(session_id, timeout=30.0)` | Returns one `AgentMessage` or `None` on timeout. Returns `None` immediately for an unknown session. |
| Async stream | `async for m in bus.receive_stream(session_id)` | Yields messages until `_running` becomes false. Internally polls with a 1 s timeout so shutdown is observed promptly. Powers the WebSocket endpoint. |

## Orchestrator interaction

The orchestrator is a bus client, not a special case. Each topology is expressed in terms of `send` / `receive`:

| Topology | Bus usage |
|----------|-----------|
| `sequential` | send TASK → `receive(agent_id, timeout=orchestrator.workflow_timeout)` per step; result feeds the next step's `previous_output` |
| `parallel` | `asyncio.gather` of sends, then `asyncio.gather` of `receive(..., timeout=60.0)` |
| `dag` | dependency set per agent from `workflow.edges`; agents dispatched once `dependencies ⊆ completed`; raises `WorkflowError("DAG deadlock detected")` if nothing is runnable |
| `router` | first agent receives the task plus `available_workers`; its `route_to` field selects the worker; falls back to `workers[0]` |
| `swarm` | each agent broadcasts a `notification` (`joined_swarm`), then consumes up to 3 `task`/`handoff` messages with a 30 s idle timeout |

> Note: the orchestrator addresses queues by `agent_config.agent_id`, while sessions are registered under an auto-generated `session_id`. Deployments that rely on `receive()` returning orchestrator tasks should register sessions with `session_id == agent_id`.

## Failure modes

| Symptom | Cause | Mitigation |
|---------|-------|------------|
| `MessageBusError: Message bus is not running` | `send()` before `start()` | Call `init_message_bus()`; in the API this is handled by the lifespan hook |
| `message_queue_full` in logs | Consumer slower than producer, >1000 backlog | Scale consumers, shorten `ttl`, or reduce broadcast fan-out |
| `redis_connection_failed` then memory-only | Redis unreachable at startup | Check `AGENTMESH_REDIS__URL`; note the bus keeps running |
| `receive()` returns `None` forever | Session never registered, or unregistered by a completed workflow | Verify with `GET /api/v1/sessions` |
| Broadcast not received by sender | By design — `send()` skips `sid == message.sender_id` | Deliver to self explicitly if needed |

## Configuration

```yaml
message_bus:
  backend: "redis"          # redis | memory
  max_message_size: 1048576 # 1 MB
  default_ttl: 3600
  retry_max_attempts: 3
  retry_backoff_base: 1.0

redis:
  url: "redis://localhost:6379/0"
  channel_prefix: "agentmesh"
```

Environment overrides use the `AGENTMESH_` prefix with `__` as the nesting delimiter:

```bash
export AGENTMESH_MESSAGE_BUS__BACKEND=memory
export AGENTMESH_REDIS__URL=redis://redis:6379/0
```

## Related

- [Architecture Overview](overview.md)
- [Data Model](data-model.md)
- [WebSocket API](../api/websocket.md)
- [Workflows Guide](../guides/workflows.md)
