# Cross-Session Messaging Guide

AgentMesh implements the Claude Code cross-session messaging pattern, enabling agents in different sessions to discover each other, communicate, and hand off tasks without human intervention.

## Table of Contents

- [Concept Overview](#concept-overview)
- [Session Registration and Discovery](#session-registration-and-discovery)
- [Point-to-Point Messaging](#point-to-point-messaging)
- [Broadcast Messaging](#broadcast-messaging)
- [Handoff Protocol](#handoff-protocol)
- [Query-Response Pattern](#query-response-pattern)
- [Cross-Session Memory Sharing](#cross-session-memory-sharing)
- [WebSocket Real-Time Streaming](#websocket-real-time-streaming)
- [Best Practices](#best-practices)

---

## Concept Overview

Cross-session messaging allows agents to communicate across isolated session boundaries. This is the key pattern that enables:

- **Agent discovery**: Agents find what peers are available (ListAgents)
- **Task delegation**: One agent hands off work to another
- **Information sharing**: Agents share context and findings
- **Collaborative problem-solving**: Multiple agents coordinate on complex tasks

```
┌──────────────────┐         ┌──────────────────┐
│   Session A      │         │   Session B      │
│  ┌────────────┐  │         │  ┌────────────┐  │
│  │  Agent 1   │◄─┼─────────┼─►│  Agent 2   │  │
│  └────────────┘  │ Message │  └────────────┘  │
│       │          │   Bus   │       │          │
│       ▼          │         │       ▼          │
│  ┌────────────┐  │         │  ┌────────────┐  │
│  │  Memory    │  │         │  │  Memory    │  │
│  └────────────┘  │         │  └────────────┘  │
└──────────────────┘         └──────────────────┘
         │                           │
         └───────────┬───────────────┘
                     │
         ┌───────────▼───────────┐
         │  Cross-Session Memory │
         │  (Shared Context)     │
         └───────────────────────┘
```

---

## Session Registration and Discovery

### Registering a Session

Before an agent can communicate, its session must be registered on the message bus:

```python
from agentmesh.core.models import SessionInfo, AgentStatus
from agentmesh.message_bus import get_message_bus

bus = get_message_bus()
await bus.start()

# Create and register a session
session = SessionInfo(
    agent_id="agent-abc123",
    workflow_execution_id="exec-xyz",
    status=AgentStatus.IDLE,
    metadata={"department": "engineering", "capability": "code-review"},
)
await bus.register_session(session)
```

### Discovering Peers (ListAgents Pattern)

The ListAgents pattern lets an agent discover all reachable peers:

```python
# Discover all active peer agents
peers = await bus.list_agents(my_session_id)

for peer in peers:
    print(f"Agent: {peer.agent_id}")
    print(f"Session: {peer.session_id}")
    print(f"Status: {peer.status.value}")
    print(f"Last Active: {peer.last_active.isoformat()}")
    print("---")
```

### Session State Management

```python
# Check session status
session_info = bus._sessions.get(session_id)
if session_info:
    print(f"Message count: {session_info.message_count}")
    print(f"Created: {session_info.created_at}")

# Update session metadata
session_info.metadata["last_task"] = "code-review-completed"
session_info.message_count += 1
```

---

## Point-to-Point Messaging

Send a message directly to a specific agent session.

### Sending a Direct Message

```python
from agentmesh.core.models import AgentMessage, MessageType, MessagePriority

# Create a task message for a specific agent
message = AgentMessage(
    message_type=MessageType.TASK,
    priority=MessagePriority.HIGH,
    sender_id="my-session-id",
    receiver_id="target-session-id",  # Specific recipient
    content={
        "task": "Review this pull request",
        "pr_url": "https://github.com/org/repo/pull/123",
        "files_changed": 15,
    },
    context_summary="This PR adds a new authentication module. Focus on security review.",
    session_id="my-session-id",
    ttl=3600,  # Message expires after 1 hour
)

# Send via message bus
message_id = await bus.send(message)
print(f"Message sent: {message_id}")
```

### Receiving Messages

```python
# Blocking receive with timeout
msg = await bus.receive(my_session_id, timeout=30.0)
if msg:
    print(f"Received {msg.message_type.value} from {msg.sender_id}")
    print(f"Content: {msg.content}")
    print(f"Context: {msg.context_summary}")

# Non-blocking receive (via queue)
try:
    queue = bus._message_queues[my_session_id]
    msg = queue.get_nowait()
except asyncio.QueueEmpty:
    print("No messages available")
```

### Message Types

| Type | Description | Direction |
|------|-------------|-----------|
| `task` | Work assignment | orchestrator -> agent |
| `result` | Work output | agent -> orchestrator |
| `query` | Information request | agent -> agent |
| `response` | Information answer | agent -> agent |
| `notification` | Status announcement | broadcast |
| `heartbeat` | Liveness check | agent -> bus |
| `handoff` | Task delegation | agent -> agent |
| `error` | Error report | agent -> orchestrator |

### Message Priority

```python
from agentmesh.core.models import MessagePriority

# Critical: Must be processed immediately
MessagePriority.CRITICAL

# High: Process before normal messages
MessagePriority.HIGH

# Normal: Default priority
MessagePriority.NORMAL

# Low: Process when idle
MessagePriority.LOW
```

---

## Broadcast Messaging

Send a message to all registered agents simultaneously.

```python
# Broadcast (receiver_id=None sends to all)
broadcast_msg = AgentMessage(
    message_type=MessageType.NOTIFICATION,
    sender_id="orchestrator",
    receiver_id=None,  # None = broadcast to all
    content={
        "event": "workflow_completed",
        "workflow_id": "wf-abc",
        "result": "success",
        "duration_seconds": 45.3,
    },
)
await bus.send(broadcast_msg)
```

---

## Handoff Protocol

The handoff protocol is the core cross-session collaboration primitive. It enables one agent to delegate a task to another agent with full context.

### Basic Handoff

```python
# Agent A hands off a subtask to Agent B
handoff_msg = await bus.handoff(
    from_session_id="sess-analyst",
    to_session_id="sess-writer",
    content={
        "task": "Write executive summary",
        "data": {"revenue": "$10M", "growth": "15%", "key_findings": ["..."]},
    },
    context_summary=(
        "Based on Q3 financial analysis: revenue grew 15% QoQ to $10M, "
        "driven by new product launch in APAC. Customer churn decreased 2%."
    ),
)
```

### Handoff via API

```python
# REST API
response = await client.post("/api/v1/messages/handoff", params={
    "from_session": "sess-analyst",
    "to_session": "sess-writer",
    "content": json.dumps({"task": "Write report"}),
    "context_summary": "Q3 analysis complete. Revenue +15%.",
})
```

### Handoff Message Structure

```json
{
    "message_id": "msg-abc123def456",
    "message_type": "handoff",
    "priority": "high",
    "sender_id": "sess-analyst",
    "receiver_id": "sess-writer",
    "content": {
        "task": "Write executive summary",
        "data": {
            "revenue": "$10M",
            "growth": "15%"
        }
    },
    "context_summary": "Based on Q3 financial analysis...",
    "correlation_id": "corr-xyz789",
    "ttl": 3600
}
```

### Full Handoff Workflow Example

```python
from agentmesh.message_bus import get_message_bus
from agentmesh.core.models import SessionInfo, AgentMessage, MessageType

bus = get_message_bus()
await bus.start()

# Register two sessions
analyst_session = SessionInfo(agent_id="analyst")
writer_session = SessionInfo(agent_id="writer")
await bus.register_session(analyst_session)
await bus.register_session(writer_session)

# Analyst discovers peers
peers = await bus.list_agents(analyst_session.session_id)
writer_peer = next(p for p in peers if p.agent_id == "writer")

# Analyst hands off work to writer
await bus.handoff(
    from_session_id=analyst_session.session_id,
    to_session_id=writer_peer.session_id,
    content={"report_data": {...}},
    context_summary="Analysis complete. Key metrics: revenue +15%, churn -2%.",
)

# Writer receives the handoff
msg = await bus.receive(writer_session.session_id, timeout=30.0)
if msg and msg.message_type == MessageType.HANDOFF:
    print(f"Received handoff from {msg.sender_id}")
    print(f"Context: {msg.context_summary}")
    print(f"Task: {msg.content['report_data']}")

await bus.unregister_session(analyst_session.session_id)
await bus.unregister_session(writer_session.session_id)
```

---

## Query-Response Pattern

For synchronous request-response communication between agents.

```python
# Agent A queries Agent B and waits for response
response = await bus.query_agent(
    from_session_id="sess-analyst",
    to_session_id="sess-database",
    query="What was the Q3 revenue for APAC region?",
    timeout=60.0,
)

if response:
    print(f"Answer: {response.content}")
else:
    print("Query timed out - no response received")
```

### How It Works

1. Sender creates a `QUERY` message with a unique `correlation_id`
2. Sender sends the query via the message bus
3. Sender waits for a `RESPONSE` message with matching `correlation_id`
4. Receiver processes the query and sends a response
5. If no response within timeout, returns `None`

---

## Cross-Session Memory Sharing

Agents can persist and share context across session boundaries using `CrossSessionMemory`.

### Sharing Context

```python
from agentmesh.memory import CrossSessionMemory

cross_memory = CrossSessionMemory()

# Agent A shares findings with Agent B
cross_memory.share_context(
    from_session="sess-analyst",
    to_session="sess-writer",
    context=(
        "Q3 Results: Revenue $10M (+15% QoQ), "
        "Gross Margin 72%, New Customers +500, "
        "Churn Rate 2.1% (-0.5pp)"
    ),
    key="q3-financial-summary",
)
```

### Retrieving Shared Context

```python
# Agent B retrieves all contexts shared with it
contexts = cross_memory.get_shared_contexts("sess-writer")
for ctx in contexts:
    print(f"From: {ctx['from']}")
    print(f"Context: {ctx['context']}")
    print(f"Timestamp: {ctx['timestamp']}")

# Get a consolidated summary
summary = cross_memory.get_context_summary("sess-writer")
print(f"Summary: {summary}")
```

### Memory Manager Integration

```python
from agentmesh.memory import MemoryManager

manager = MemoryManager()

# Session-level memory (conversation history)
session_mem = manager.get_session_memory("sess-analyst")
session_mem.add("user", "Analyze Q3 financials")

# Cross-session sharing
manager.cross_session.share_context(
    from_session="sess-analyst",
    to_session="sess-writer",
    context="Key findings from analysis...",
)

# Vector memory for semantic search
await manager.vector.add(
    content="Q3 revenue was $10M with 15% growth",
    embedding=[0.1, 0.2, ...],
)

# Cleanup when done
manager.cleanup_session("sess-analyst")
```

---

## WebSocket Real-Time Streaming

### Connecting to a Session Stream

```python
import asyncio
import websockets
import json

async def listen_to_session(session_id: str):
    uri = f"ws://localhost:8000/ws/{session_id}"
    async with websockets.connect(uri) as ws:
        print(f"Connected to session {session_id}")
        async for message in ws:
            data = json.loads(message)
            print(f"[{data['type']}] from {data['sender']}: {data['content']}")
            print(f"  Message ID: {data['message_id']}")
            print(f"  Timestamp: {data['timestamp']}")

asyncio.run(listen_to_session("my-monitor-session"))
```

### WebSocket Message Format

```json
{
    "type": "task",
    "sender": "orchestrator",
    "content": {"task": "Analyze data", "step": 1},
    "message_id": "msg-abc123def456",
    "timestamp": "2026-08-10T10:30:00"
}
```

### Monitoring Workflows via WebSocket

```python
async def monitor_workflow(workflow_id: str):
    monitor_session = f"monitor-{workflow_id}"
    uri = f"ws://localhost:8000/ws/{monitor_session}"

    async with websockets.connect(uri) as ws:
        print(f"Monitoring workflow: {workflow_id}")
        async for message in ws:
            data = json.loads(message)
            if data["type"] == "notification":
                print(f"[{data['content'].get('event')}] {data['sender']}")
            elif data["type"] in ("result", "error"):
                print(f"[{data['type'].upper()}] {data['content']}")
```

---

## Best Practices

1. **Always register sessions**: Ensure sessions are registered on the message bus before attempting communication
2. **Handle timeouts**: Always set appropriate timeouts for `receive()` and `query_agent()` calls
3. **Clean up sessions**: Unregister sessions when done to prevent resource leaks
4. **Use correlation IDs**: For request-response patterns, use correlation IDs to match responses
5. **Include context summaries**: When handing off tasks, always include meaningful context
6. **Check peer availability**: Verify peer status before sending messages
7. **Use appropriate message types**: Choose the right `MessageType` for clear semantics
8. **Set TTL values**: Configure appropriate message TTL to prevent stale messages
9. **Handle errors gracefully**: Agents should handle `ERROR` messages and timeouts
10. **Monitor message counts**: Track `message_count` on sessions to detect anomalies
