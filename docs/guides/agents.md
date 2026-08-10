# Agents Guide

This guide covers creating, configuring, and managing agents in AgentMesh.

## Table of Contents

- [Agent Lifecycle](#agent-lifecycle)
- [Creating Agents](#creating-agents)
- [Agent Configuration](#agent-configuration)
- [Agent Roles](#agent-roles)
- [Managing Agents](#managing-agents)
- [Agent Tools](#agent-tools)
- [Agent Memory](#agent-memory)
- [Agent Sessions](#agent-sessions)
- [Best Practices](#best-practices)

---

## Agent Lifecycle

An agent in AgentMesh goes through these states:

```
┌────────┐   register   ┌─────────┐   execute   ┌─────────┐
│ (none) │─────────────▶│  IDLE   │────────────▶│ RUNNING │
└────────┘              └─────────┘             └────┬────┘
                                                     │
                              ┌───────────────────────┼──────────────────┐
                              ▼                       ▼                  ▼
                         ┌─────────┐           ┌──────────┐      ┌─────────┐
                         │COMPLETED│           │  FAILED  │      │ WAITING │
                         └─────────┘           └──────────┘      └────┬────┘
                                                                      │
                                                                      ▼
                                                                ┌─────────┐
                                                                │ RUNNING │
                                                                └─────────┘
```

| Status | Description |
|--------|-------------|
| `idle` | Agent registered but not currently executing |
| `running` | Agent actively processing a task |
| `waiting` | Agent waiting for input or peer response |
| `completed` | Agent finished its task successfully |
| `failed` | Agent encountered an error |
| `paused` | Agent execution paused |
| `terminated` | Agent forcibly terminated |

---

## Creating Agents

### Via REST API

```python
import httpx

async def create_agent():
    async with httpx.AsyncClient(base_url="http://localhost:8000") as client:
        response = await client.post("/api/v1/agents", json={
            "name": "my-researcher",
            "role": "worker",
            "system_prompt": "You are a research agent. Gather and analyze information.",
            "provider": "openai",
            "model": "gpt-5.6-luna",
            "temperature": 0.3,
            "max_tokens": 8192,
            "memory_enabled": True,
            "sandbox_type": "docker",
        })
        return response.json()
```

### Via Python SDK

```python
from agentmesh_sdk import AgentMeshClient

async with AgentMeshClient() as client:
    agent = await client.agents.create(
        name="my-researcher",
        role="worker",
        system_prompt="You are a research agent.",
        provider="openai",
        model="gpt-5.6-luna",
        temperature=0.3,
    )
    print(f"Created agent: {agent['agent_id']}")
```

### Via CLI

```bash
# Create an agent
agentmesh agent create \
    --name my-researcher \
    --role worker \
    --provider openai \
    --model gpt-5.6-luna \
    --temperature 0.3

# Create with system prompt from file
agentmesh agent create \
    --name analyst \
    --role worker \
    --provider anthropic \
    --prompt-file ./prompts/analyst.txt
```

### Programmatic Creation

```python
from agentmesh.core.models import AgentConfig, AgentRole, SandboxType, ToolDefinition

agent = AgentConfig(
    name="data-analyst",
    role=AgentRole.WORKER,
    system_prompt=(
        "You are a data analyst. Analyze data and provide insights. "
        "Use tools when you need to fetch or process data."
    ),
    provider="deepseek",
    model="deepseek-v4-flash",
    temperature=0.5,
    max_tokens=4096,
    memory_enabled=True,
    sandbox_type=SandboxType.DOCKER,
    tools=[
        ToolDefinition(
            name="read_file",
            description="Read file contents",
            parameters={
                "type": "object",
                "properties": {
                    "path": {"type": "string", "description": "File path"}
                },
                "required": ["path"],
            },
        ),
    ],
    permissions=["agent:create", "message:send", "tool:execute"],
    metadata={"department": "analytics", "version": "1.0"},
)
```

---

## Agent Configuration

### Full Configuration Reference

| Field | Type | Required | Default | Description |
|-------|------|----------|---------|-------------|
| `agent_id` | str | No | auto-generated | Unique agent identifier |
| `name` | str | Yes | - | Human-readable agent name |
| `role` | AgentRole | No | `worker` | Agent role in workflows |
| `system_prompt` | str | No | `""` | System instructions for the LLM |
| `model` | str | No | `""` | Model name (uses provider default if empty) |
| `provider` | str | No | `"openai"` | LLM provider name |
| `temperature` | float | No | `0.7` | Response randomness (0.0-2.0) |
| `max_tokens` | int | No | `4096` | Maximum output tokens |
| `tools` | List[ToolDefinition] | No | `[]` | Tools available to the agent |
| `memory_enabled` | bool | No | `True` | Enable session memory |
| `sandbox_type` | SandboxType | No | `docker` | Execution sandbox type |
| `permissions` | List[str] | No | `[]` | RBAC permissions |
| `metadata` | Dict | No | `{}` | Custom metadata key-value pairs |

### Provider-Specific Configuration

```python
# OpenAI
AgentConfig(name="gpt-agent", provider="openai", model="gpt-5.6-luna")

# Anthropic Claude
AgentConfig(name="claude-agent", provider="anthropic", model="claude-sonnet-5")

# DeepSeek
AgentConfig(name="ds-agent", provider="deepseek", model="deepseek-v4-flash")

# Google Gemini
AgentConfig(name="gemini-agent", provider="gemini", model="gemini-2.5-pro")

# Alibaba Qwen
AgentConfig(name="qwen-agent", provider="qwen", model="qwen3.7-plus")

# Zhipu GLM
AgentConfig(name="glm-agent", provider="zhipu", model="glm-4.5-plus")

# Moonshot Kimi
AgentConfig(name="kimi-agent", provider="kimi", model="kimi-k2")

# Local via Ollama
AgentConfig(name="local-agent", provider="ollama", model="llama3.3")
```

---

## Agent Roles

### Role Overview

| Role | Description | Typical Use |
|------|-------------|-------------|
| `orchestrator` | Coordinates workflow execution, routes tasks | Router topology, workflow manager |
| `worker` | Executes assigned tasks | General-purpose task processing |
| `reviewer` | Reviews outputs, provides quality checks | Code review, content verification |
| `observer` | Monitors workflow, collects metrics | Logging, monitoring, auditing |

### Role Selection Guidelines

```python
from agentmesh.core.models import AgentRole

# Orchestrator: Manages workflow, makes routing decisions
router = AgentConfig(
    name="task-router",
    role=AgentRole.ORCHESTRATOR,
    system_prompt="Analyze tasks and route to appropriate workers.",
)

# Worker: Executes tasks
researcher = AgentConfig(
    name="researcher",
    role=AgentRole.WORKER,
    system_prompt="Research and gather information.",
)

# Reviewer: Validates outputs
reviewer = AgentConfig(
    name="quality-checker",
    role=AgentRole.REVIEWER,
    system_prompt="Review outputs for accuracy and completeness.",
)

# Observer: Passively monitors
monitor = AgentConfig(
    name="metrics-collector",
    role=AgentRole.OBSERVER,
    system_prompt="Collect and report workflow metrics.",
)
```

---

## Managing Agents

### List All Agents

```python
# API
response = await client.get("/api/v1/agents")
agents = response.json()["agents"]

# SDK
agents = await client.agents.list()

# CLI
# agentmesh agent list
```

### Get Agent Details

```python
# API
response = await client.get(f"/api/v1/agents/{agent_id}")
agent = response.json()

# SDK
agent = await client.agents.get(agent_id)
```

### Update Agent

Agents are immutable after creation. To modify an agent:
1. Delete the existing agent
2. Create a new agent with updated configuration

```python
await client.agents.delete(old_agent_id)
new_agent = await client.agents.create(
    name="updated-agent",
    role="worker",
    provider="openai",
    model="gpt-5.6-luna",
    temperature=0.5,  # Updated parameter
)
```

### Delete Agent

```python
# API
response = await client.delete(f"/api/v1/agents/{agent_id}")

# SDK
await client.agents.delete(agent_id)
```

### Agent State Tracking

```python
from agentmesh.core.models import AgentState, AgentStatus

state = AgentState(
    agent_id="agent-abc123",
    status=AgentStatus.RUNNING,
    current_task="Analyze Q3 financial data",
    session_id="sess-xyz789",
    tokens_used=12450,
    tool_calls_count=15,
    errors_count=0,
)
```

---

## Agent Tools

Agents can use built-in and custom tools for file operations, web access, code execution, and communication.

### Built-in Tools

| Tool | Description |
|------|-------------|
| `read_file` | Read file contents |
| `write_file` | Write content to file |
| `list_files` | List directory contents |
| `web_fetch` | Fetch URL content |
| `execute_python` | Execute Python code |
| `execute_shell` | Execute shell commands |
| `send_message` | Send message to another agent |
| `get_current_time` | Get current timestamp |
| `parse_json` | Parse JSON strings |

### Adding Tools to an Agent

```python
from agentmesh.core.models import ToolDefinition

agent = AgentConfig(
    name="tool-user",
    role=AgentRole.WORKER,
    provider="openai",
    tools=[
        ToolDefinition(
            name="read_file",
            description="Read file contents",
            parameters={
                "type": "object",
                "properties": {
                    "path": {"type": "string"}
                },
                "required": ["path"],
            },
            timeout=30,
            max_retries=2,
        ),
        ToolDefinition(
            name="web_fetch",
            description="Fetch web content",
            parameters={
                "type": "object",
                "properties": {
                    "url": {"type": "string"},
                    "method": {"type": "string", "enum": ["GET", "POST"]},
                },
                "required": ["url"],
            },
            timeout=60,
        ),
    ],
)
```

### Executing Tools via API

```python
# List available tools
response = await client.get("/api/v1/tools")

# Execute a tool
response = await client.post("/api/v1/tools/execute_python/execute", json={
    "code": "result = sum(range(100))"
})
```

---

## Agent Memory

Agents have access to a three-layer memory system:

### Session Memory

Per-session conversation history with auto-summarization:

```python
from agentmesh.memory import SessionMemory

memory = SessionMemory(session_id="sess-123")
memory.add("user", "Analyze this dataset")
memory.add("assistant", "I'll start by examining the structure...")

messages = memory.get_messages()
# Returns: [{"role": "user", "content": "Analyze..."}, {"role": "assistant", ...}]
```

### Cross-Session Memory

Share context between different agent sessions:

```python
from agentmesh.memory import CrossSessionMemory

cross_mem = CrossSessionMemory()
cross_mem.share_context(
    from_session="sess-analyst",
    to_session="sess-writer",
    context="Key finding: Revenue increased 15% QoQ due to new product launch.",
)
```

### Vector Memory

Semantic search over past interactions:

```python
from agentmesh.memory import VectorMemory

vector_mem = VectorMemory()
await vector_mem.add(
    content="Q3 revenue was $10M",
    embedding=[0.1, 0.2, 0.3, ...],  # 1536-dim embedding
    metadata={"quarter": "Q3", "metric": "revenue"},
)

# Search for similar memories
similar = await vector_mem.search(
    query_embedding=[0.15, 0.25, 0.35, ...],
    top_k=5,
)
```

---

## Agent Sessions

### Session Lifecycle

```
Create Session ──▶ Register on Message Bus ──▶ Execute Tasks ──▶ Unregister
```

### Creating Sessions

Sessions are created automatically when workflows execute, but can also be managed manually:

```python
from agentmesh.core.models import SessionInfo
from agentmesh.message_bus import get_message_bus

bus = get_message_bus()
await bus.start()

session = SessionInfo(
    agent_id="agent-abc",
    workflow_execution_id="exec-xyz",
)
await bus.register_session(session)

# ... agent works ...

await bus.unregister_session(session.session_id)
```

### Session Peer Discovery

Agents can discover other active sessions using the ListAgents pattern:

```python
# List all active peer agents
peers = await bus.list_agents(my_session_id)
for peer in peers:
    print(f"Found peer: {peer.agent_id} (status: {peer.status})")

# Send a message to a discovered peer
from agentmesh.core.models import AgentMessage, MessageType

msg = AgentMessage(
    message_type=MessageType.QUERY,
    sender_id=my_session_id,
    receiver_id=peers[0].session_id,
    content="Can you help with data analysis?",
)
await bus.send(msg)
```

---

## Best Practices

1. **Clear system prompts**: Write focused, specific system prompts that define the agent's role and constraints
2. **Appropriate roles**: Use `orchestrator` for coordination, `worker` for execution, `reviewer` for validation
3. **Temperature tuning**: Use lower temperature (0.1-0.3) for factual tasks, higher (0.7-1.0) for creative ones
4. **Tool permissions**: Only grant tools that the agent actually needs
5. **Memory management**: Enable memory for stateful agents, disable for stateless workers
6. **Sandbox selection**: Use `process` for trusted code, `docker` for untrusted or isolated execution
7. **Metadata usage**: Use metadata to organize agents by department, version, or capability
8. **Error monitoring**: Track `errors_count` in agent state to identify problematic agents
9. **Session cleanup**: Always unregister sessions when done to prevent resource leaks
10. **Provider fallback**: Consider configuring multiple providers for resilience
