# WebSocket API

Real-time message streaming from the AgentMesh message bus.

Implementation: `websocket_endpoint` in `src/agentmesh/api/__init__.py`.

## Endpoint

```
ws://<host>:8000/ws/{session_id}
wss://<host>/ws/{session_id}        # through a TLS-terminating ingress
```

| Property | Value |
|----------|-------|
| Path parameter | `session_id` — any string; identifies the bus queue to stream |
| Subprotocol | none |
| Authentication | **none today** — the handshake is accepted unconditionally |
| Direction | server → client only; inbound frames are not read |
| Encoding | JSON text frames (`websocket.send_json`) |

> The endpoint calls `websocket.accept()` before any validation. Anyone who can reach the port can subscribe to any session's traffic. Place it behind an authenticating proxy, and see the [security hardening checklist](../architecture/security.md#hardening-checklist).

## Connection lifecycle

```mermaid
sequenceDiagram
    participant C as Client
    participant WS as /ws/{session_id}
    participant BUS as MessageBus

    C->>WS: HTTP Upgrade
    WS-->>C: 101 Switching Protocols (accept)
    WS->>WS: ws_connections[session_id] = websocket
    alt session_id not registered on the bus
        WS->>BUS: register_session(SessionInfo(session_id, agent_id="ws-"+session_id))
    end
    loop receive_stream(session_id)
        BUS-->>WS: AgentMessage
        WS-->>C: JSON frame
    end
    C--xWS: close / network drop
    WS->>WS: ws_connections.pop(session_id)
    WS->>BUS: unregister_session(session_id)
```

Key behaviours:

1. **Auto-registration.** If `session_id` is not already on the bus, a `SessionInfo` is created with `agent_id = "ws-{session_id}"`. This makes the connection immediately discoverable by `GET /api/v1/sessions` and by peers via `list_agents()`.
2. **Streaming.** Frames come from `MessageBus.receive_stream(session_id)`, which polls the session's `asyncio.Queue` with a 1-second timeout and yields whatever arrives, until the bus stops.
3. **Destructive cleanup.** On disconnect the `finally` block calls `unregister_session(session_id)` — this deletes the queue and drops any undelivered messages, **even if the session was pre-existing and owned by a running workflow**. Do not open a WebSocket against a `session_id` that belongs to an executing workflow; use a dedicated observer session ID instead.
4. **Consumption is exclusive.** The queue is drained by the WebSocket. A concurrent `receive()` on the same session competes for the same messages.

## Server → client frame

Every frame has this exact shape — it is a projection of `AgentMessage`, not the full model:

```json
{
  "type": "task",
  "sender": "orchestrator",
  "content": {"task": "Summarise Q3 revenue", "step": 1},
  "message_id": "msg-4d90e7c1a83b62f5",
  "timestamp": "2026-08-10T09:14:22.481203"
}
```

| Field | Source | Type |
|-------|--------|------|
| `type` | `message.message_type.value` | `task` \| `result` \| `query` \| `response` \| `notification` \| `heartbeat` \| `handoff` \| `error` |
| `sender` | `message.sender_id` | `string` |
| `content` | `message.content` | any JSON value |
| `message_id` | `message.message_id` | `string` |
| `timestamp` | `message.created_at.isoformat()` | naive ISO 8601, UTC |

Fields present on `AgentMessage` but **not** forwarded: `priority`, `receiver_id`, `session_id`, `workflow_id`, `context_summary`, `reply_to`, `correlation_id`, `ttl`, `expires_at`, `metadata`. If you need them, fetch the message by ID or extend the endpoint.

### Frame types in practice

| `type` | Typical producer | Typical `content` |
|--------|------------------|-------------------|
| `task` | Orchestrator dispatching a step | `{"task": str, "previous_output": any, "step": int}` |
| `result` | Agent returning work | agent-defined |
| `query` | `bus.query_agent()` | the query string |
| `response` | Answer to a query | agent-defined |
| `notification` | Swarm join announcements | `{"event": "joined_swarm", "agent_name": str, "capabilities": str}` |
| `handoff` | `bus.handoff()` / `POST /api/v1/messages/handoff` | caller-supplied dict |
| `heartbeat` | Liveness signalling | usually `{}` |
| `error` | Failure propagation | `{"error": str}` |

## Subscribe protocol

There is no in-band subscribe/unsubscribe command — **the URL is the subscription**. The set of messages you receive is exactly the set routed to `session_id` by the bus:

* every message sent with `receiver_id == session_id`, plus
* every broadcast (`receiver_id: null`) whose `sender_id != session_id`.

### Subscribing to a workflow

```mermaid
flowchart LR
    A[Choose observer id<br/>e.g. ui-dashboard-1] --> B[Open ws://host/ws/ui-dashboard-1]
    B --> C[POST /api/v1/workflows/wf-x/execute]
    C --> D[Broadcasts arrive on the observer socket]
```

Because broadcasts reach every registered session, an observer socket sees all `receiver_id: null` traffic. Targeted messages to a specific agent are **not** mirrored to observers — subscribe with that agent's own session ID to see them.

### Filtering

Filter client-side on `type` and `sender`:

```js
socket.onmessage = (event) => {
  const frame = JSON.parse(event.data);
  if (frame.type !== "result") return;
  if (frame.sender !== "agent-writer0001") return;
  render(frame.content);
};
```

### Sending messages

The endpoint never reads from the socket. To inject a message, use the REST API on the same server:

```bash
curl -X POST http://localhost:8000/api/v1/messages \
  -H "Content-Type: application/json" \
  -d '{
        "message_type": "task",
        "sender_id": "ui-dashboard-1",
        "receiver_id": "agent-researcher01",
        "content": {"task": "Start the analysis"}
      }'
```

## Reconnect rules

The server implements no keepalive, no ping/pong timer, and no replay buffer. Clients must handle reconnection.

### Required client behaviour

| Rule | Detail |
|------|--------|
| Reconnect on any close | Both clean (`1000`) and abnormal (`1006`) closes end the stream permanently |
| Exponential backoff | Start at 1 s, double to a 30 s ceiling, add ±20 % jitter to avoid a thundering herd across dashboard tabs |
| Stable session ID | Reuse the same `session_id` so the same logical subscription is restored |
| Assume message loss | On disconnect the queue is destroyed; anything sent while offline is gone. Re-sync via REST (`GET /api/v1/workflows/executions`, `GET /api/v1/sessions`) after reconnecting |
| Deduplicate | A reconnect may re-deliver a frame that was in flight. Track the last ~100 `message_id` values and drop repeats |
| Cap attempts in UI contexts | After ~10 consecutive failures surface a "disconnected" state rather than looping forever |

### Reference implementation (browser / TypeScript)

```ts
type Frame = {
  type: string;
  sender: string;
  content: unknown;
  message_id: string;
  timestamp: string;
};

export class AgentMeshSocket {
  private ws?: WebSocket;
  private attempt = 0;
  private closedByUser = false;
  private seen = new Set<string>();

  constructor(
    private readonly baseUrl: string,   // ws://localhost:8000
    private readonly sessionId: string,
    private readonly onFrame: (f: Frame) => void,
    private readonly onState: (s: "open" | "closed" | "retrying") => void,
  ) {}

  connect(): void {
    this.closedByUser = false;
    this.ws = new WebSocket(`${this.baseUrl}/ws/${this.sessionId}`);

    this.ws.onopen = () => {
      this.attempt = 0;
      this.onState("open");
    };

    this.ws.onmessage = (event) => {
      const frame = JSON.parse(event.data) as Frame;
      if (this.seen.has(frame.message_id)) return;   // dedupe
      this.seen.add(frame.message_id);
      if (this.seen.size > 100) {
        this.seen.delete(this.seen.values().next().value as string);
      }
      this.onFrame(frame);
    };

    this.ws.onclose = () => {
      this.onState(this.closedByUser ? "closed" : "retrying");
      if (!this.closedByUser) this.scheduleReconnect();
    };

    this.ws.onerror = () => this.ws?.close();
  }

  private scheduleReconnect(): void {
    const base = Math.min(1000 * 2 ** this.attempt, 30_000);
    const jitter = base * (0.8 + Math.random() * 0.4);
    this.attempt += 1;
    setTimeout(() => this.connect(), jitter);
  }

  close(): void {
    this.closedByUser = true;
    this.ws?.close(1000, "client shutdown");
  }
}
```

Usage:

```ts
const socket = new AgentMeshSocket(
  "ws://localhost:8000",
  "ui-dashboard-1",
  (frame) => console.log(frame.type, frame.sender, frame.content),
  (state) => console.log("connection:", state),
);
socket.connect();
```

### Reference implementation (Python)

```python
import asyncio
import json
import random

import websockets


async def stream(session_id: str, base_url: str = "ws://localhost:8000") -> None:
    attempt = 0
    seen: list[str] = []

    while True:
        try:
            async with websockets.connect(f"{base_url}/ws/{session_id}") as ws:
                attempt = 0
                print("connected")
                async for raw in ws:
                    frame = json.loads(raw)
                    if frame["message_id"] in seen:
                        continue
                    seen.append(frame["message_id"])
                    del seen[:-100]
                    print(f"[{frame['type']}] {frame['sender']}: {frame['content']}")
        except (websockets.ConnectionClosed, OSError) as exc:
            delay = min(2 ** attempt, 30) * (0.8 + random.random() * 0.4)
            attempt += 1
            print(f"disconnected ({exc}); retrying in {delay:.1f}s")
            await asyncio.sleep(delay)


asyncio.run(stream("ui-dashboard-1"))
```

## Close codes

| Code | Meaning here | Client action |
|------|--------------|---------------|
| `1000` | Normal closure, usually client-initiated | Reconnect only if the user expects to stay subscribed |
| `1001` | Server going away (pod terminating, rolling update) | Reconnect with backoff — a new replica will accept |
| `1006` | Abnormal closure, no close frame (network drop, LB idle timeout) | Reconnect with backoff |
| `1011` | Unhandled server error — logged server-side as `websocket_error` | Reconnect; check server logs if it repeats |

## Operating behind a proxy

Ingress and load balancers usually close idle WebSockets. AgentMesh sends nothing during idle periods, so raise the timeouts:

```yaml
# nginx ingress annotations
nginx.ingress.kubernetes.io/proxy-read-timeout: "3600"
nginx.ingress.kubernetes.io/proxy-send-timeout: "3600"
```

With multiple API replicas, `ws_connections` and the in-process queues are **per pod**. A client connected to pod A does not see messages produced on pod B unless the Redis-backed bus is fan-in enabled. For deterministic behaviour with `replicaCount > 1`, enable sticky sessions on the ingress or run a single dedicated streaming replica.

## Server-side logging

| Event | When |
|-------|------|
| `websocket_connected` (`session_id`) | after `accept()` |
| `websocket_disconnected` (`session_id`) | on `WebSocketDisconnect` |
| `websocket_error` (`session_id`, `error`) | any other exception in the stream loop |

## Related

- [API Reference](reference.md)
- [Message Bus Architecture](../architecture/message-bus.md)
- [Data Model](../architecture/data-model.md)
- [SDK Overview](sdk.md)
