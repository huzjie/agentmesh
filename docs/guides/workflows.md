# Workflows Guide

AgentMesh supports 5 workflow topologies for orchestrating multi-agent collaboration. This guide covers how to create, configure, and execute workflows with detailed code examples for each topology.

## Table of Contents

- [Overview](#overview)
- [Sequential Workflows](#sequential-workflows)
- [Parallel Workflows](#parallel-workflows)
- [DAG Workflows](#dag-workflows)
- [Router Workflows](#router-workflows)
- [Swarm Workflows](#swarm-workflows)
- [Error Handling and Retries](#error-handling-and-retries)
- [Monitoring Workflow Execution](#monitoring-workflow-execution)

---

## Overview

A workflow is defined by a `WorkflowDefinition` that specifies:

- **name**: Human-readable workflow name
- **description**: Task description passed to agents
- **topology**: One of `sequential`, `parallel`, `dag`, `router`, `swarm`
- **agents**: List of `AgentConfig` objects participating in the workflow
- **edges**: Directed edges for DAG topology (source -> target)
- **conditions**: Routing conditions for router topology
- **timeout**: Maximum execution time in seconds (default: 3600)
- **auto_retry**: Whether to automatically retry failed steps (default: true)
- **max_retries**: Maximum retry attempts (default: 3)

### Creating and Executing a Workflow (API)

```python
from agentmesh.core.models import (
    WorkflowDefinition,
    WorkflowTopology,
    AgentConfig,
    AgentRole,
)

# Define agents
agents = [
    AgentConfig(name="researcher", role=AgentRole.WORKER, provider="openai"),
    AgentConfig(name="analyst", role=AgentRole.WORKER, provider="anthropic"),
    AgentConfig(name="writer", role=AgentRole.WORKER, provider="deepseek"),
]

# Create workflow
workflow = WorkflowDefinition(
    name="research-pipeline",
    description="Research a topic, analyze findings, and write a report",
    topology=WorkflowTopology.SEQUENTIAL,
    agents=agents,
    timeout=1800,
    auto_retry=True,
    max_retries=2,
)

# Execute via API
response = await client.post(
    f"/api/v1/workflows/{workflow.workflow_id}/execute",
    json=workflow.model_dump(),
)
```

### Creating and Executing a Workflow (SDK)

```python
from agentmesh_sdk import AgentMeshClient

async with AgentMeshClient() as client:
    result = await client.workflows.execute(
        name="research-pipeline",
        description="Research, analyze, and write",
        topology="sequential",
        agents=[
            {"name": "researcher", "role": "worker", "provider": "openai"},
            {"name": "analyst", "role": "worker", "provider": "anthropic"},
            {"name": "writer", "role": "worker", "provider": "deepseek"},
        ],
    )
    print(f"Execution: {result['execution_id']}")
    print(f"Status: {result['status']}")
```

---

## Sequential Workflows

Agents execute one after another. Each agent receives the previous agent's output as part of its input, enabling a chain-of-thought pipeline.

### When to Use

- Linear pipelines (research -> analyze -> write)
- Tasks with strict ordering dependencies
- Simple data transformation chains

### Code Example

```python
from agentmesh.core.models import (
    AgentConfig, AgentRole, WorkflowDefinition, WorkflowTopology,
)

# Define agents in execution order
agents = [
    AgentConfig(
        name="data-collector",
        role=AgentRole.WORKER,
        system_prompt="Collect and gather data from sources. Return structured data.",
        provider="openai",
        model="gpt-5.6-luna",
    ),
    AgentConfig(
        name="data-cleaner",
        role=AgentRole.WORKER,
        system_prompt="Clean and normalize the collected data.",
        provider="deepseek",
        model="deepseek-v4-flash",
    ),
    AgentConfig(
        name="insight-generator",
        role=AgentRole.WORKER,
        system_prompt="Generate business insights from clean data.",
        provider="anthropic",
        model="claude-sonnet-5",
    ),
]

workflow = WorkflowDefinition(
    name="data-pipeline",
    description="Collect, clean, and generate insights from data",
    topology=WorkflowTopology.SEQUENTIAL,
    agents=agents,
    timeout=3600,
)

# Orchestrator will:
# 1. Send task to data-collector with step=1
# 2. Wait for data-collector's result
# 3. Send task to data-cleaner with step=2 + previous_output
# 4. Wait for data-cleaner's result
# 5. Send task to insight-generator with step=3 + previous_output
# 6. Return final aggregated results
```

### Data Flow in Sequential Mode

```
Input Task
    │
    ▼
┌─────────────────┐
│  data-collector  │ ── output ──┐
└─────────────────┘              │
                                 ▼
                        ┌─────────────────┐
                        │   data-cleaner   │ ── output ──┐
                        └─────────────────┘              │
                                                         ▼
                                                ┌──────────────────┐
                                                │ insight-generator │ ── final output
                                                └──────────────────┘
```

Each agent's `previous_output` is available in the task message content:

```json
{
    "task": "Collect, clean, and generate insights from data",
    "previous_output": "{...data-collector output...}",
    "step": 2
}
```

---

## Parallel Workflows

All agents execute concurrently on the same task. Results are collected independently from each agent.

### When to Use

- Independent analysis from multiple perspectives
- Ensemble approaches (multiple models vote on answer)
- Fan-out operations where agents don't depend on each other

### Code Example

```python
agents = [
    AgentConfig(
        name="openai-reviewer",
        role=AgentRole.WORKER,
        system_prompt="Review code from an OpenAI perspective. Focus on performance.",
        provider="openai",
    ),
    AgentConfig(
        name="claude-reviewer",
        role=AgentRole.WORKER,
        system_prompt="Review code from an Anthropic perspective. Focus on safety.",
        provider="anthropic",
    ),
    AgentConfig(
        name="deepseek-reviewer",
        role=AgentRole.WORKER,
        system_prompt="Review code from a DeepSeek perspective. Focus on correctness.",
        provider="deepseek",
    ),
]

workflow = WorkflowDefinition(
    name="multi-model-review",
    description="Review this code snippet for bugs and improvements",
    topology=WorkflowTopology.PARALLEL,
    agents=agents,
)
```

### Data Flow in Parallel Mode

```
                      Input Task
                           │
              ┌────────────┼────────────┐
              ▼            ▼            ▼
       ┌──────────┐ ┌──────────┐ ┌──────────┐
       │ openai   │ │ claude   │ │ deepseek │
       │ reviewer │ │ reviewer │ │ reviewer │
       └──────────┘ └──────────┘ └──────────┘
              │            │            │
              └────────────┼────────────┘
                           ▼
                   Aggregated Results
```

All agents receive the same task simultaneously:

```json
{
    "task": "Review this code snippet for bugs and improvements",
    "agent_role": "worker"
}
```

Results are returned as a dictionary keyed by `agent_id`.

---

## DAG Workflows

Directed Acyclic Graph topology with explicit edge dependencies. Agents execute in topological order respecting their dependency graph.

### When to Use

- Complex pipelines with non-linear dependencies
- ML training pipelines (preprocess -> train -> evaluate)
- CI/CD-style workflows with multiple stages

### Code Example

```python
agents = [
    AgentConfig(name="preprocessor", role=AgentRole.WORKER),
    AgentConfig(name="feature-eng", role=AgentRole.WORKER),
    AgentConfig(name="model-trainer", role=AgentRole.WORKER),
    AgentConfig(name="evaluator", role=AgentRole.WORKER),
    AgentConfig(name="deployer", role=AgentRole.REVIEWER),
]

edges = [
    {"from": "preprocessor", "to": "feature-eng"},    # feature-eng depends on preprocessor
    {"from": "preprocessor", "to": "model-trainer"},   # model-trainer also depends on preprocessor
    {"from": "feature-eng", "to": "model-trainer"},     # model-trainer also depends on feature-eng
    {"from": "model-trainer", "to": "evaluator"},       # evaluator depends on model-trainer
    {"from": "evaluator", "to": "deployer"},            # deployer depends on evaluator
]

workflow = WorkflowDefinition(
    name="ml-pipeline",
    description="Train and deploy an ML model",
    topology=WorkflowTopology.DAG,
    agents=agents,
    edges=edges,
)
```

### Dependency Graph Visualization

```
    ┌──────────────┐
    │ preprocessor │
    └──────┬───────┘
           │
    ┌──────┴──────────────────┐
    ▼                         ▼
┌─────────────┐        ┌──────────────┐
│ feature-eng │───────▶│ model-trainer │
└─────────────┘        └──────┬───────┘
                              │
                              ▼
                       ┌────────────┐
                       │ evaluator  │
                       └─────┬──────┘
                             │
                             ▼
                       ┌──────────┐
                       │ deployer │
                       └──────────┘
```

### Deadlock Detection

The orchestrator detects DAG deadlocks automatically. If an agent's dependencies cannot be satisfied, a `WorkflowError` is raised with `"DAG deadlock detected"`.

### Parallelism in DAG

Agents with satisfied dependencies execute concurrently. In the example above:
- `feature-eng` and `model-trainer` both depend on `preprocessor`, so after `preprocessor` completes, both can run in parallel.
- `model-trainer` also depends on `feature-eng`, so it waits for both `preprocessor` and `feature-eng`.

---

## Router Workflows

A router agent analyzes the task and delegates to the most appropriate specialized worker agent.

### When to Use

- Task routing based on content type
- Customer support (route to correct department)
- Multi-domain question answering

### Code Example

```python
agents = [
    # First agent is the router
    AgentConfig(
        name="task-router",
        role=AgentRole.ORCHESTRATOR,
        system_prompt=(
            "You are a task router. Analyze the incoming task and determine "
            "which specialized worker should handle it. Respond with JSON: "
            '{"route_to": "<worker_name>", "reason": "<explanation>"}'
        ),
        provider="openai",
    ),
    # Specialized workers
    AgentConfig(
        name="code-expert",
        role=AgentRole.WORKER,
        system_prompt="You are a code expert. Handle programming-related tasks.",
        provider="anthropic",
    ),
    AgentConfig(
        name="data-expert",
        role=AgentRole.WORKER,
        system_prompt="You are a data expert. Handle data analysis tasks.",
        provider="openai",
    ),
    AgentConfig(
        name="writing-expert",
        role=AgentRole.WORKER,
        system_prompt="You are a writing expert. Handle content creation tasks.",
        provider="deepseek",
    ),
]

workflow = WorkflowDefinition(
    name="smart-router",
    description="Route the task to the most appropriate expert",
    topology=WorkflowTopology.ROUTER,
    agents=agents,
)
```

### Router Data Flow

```
Input Task
    │
    ▼
┌──────────────┐
│ task-router  │  Analyzes task, selects worker
└──────┬───────┘
       │ route_to: "code-expert"
       ▼
   ┌────────────┐    ┌────────────┐    ┌──────────────┐
   │ code-expert│ or │data-expert │ or │writing-expert│
   └────────────┘    └────────────┘    └──────────────┘
       │
       ▼
   Final Result
```

The router receives:
```json
{
    "task": "Route the task to the most appropriate expert",
    "available_workers": ["code-expert", "data-expert", "writing-expert"],
    "instruction": "Analyze the task and route to the most appropriate worker."
}
```

The router must respond with:
```json
{
    "route_to": "code-expert",
    "reason": "Task involves programming and code review"
}
```

---

## Swarm Workflows

Decentralized agents coordinate autonomously via the message bus. Each agent discovers peers, announces its presence, and handles tasks as they arrive.

### When to Use

- Emergent collaboration patterns
- Auction-based task allocation
- Self-organizing agent teams
- Complex multi-step negotiations

### Code Example

```python
agents = [
    AgentConfig(
        name="swarm-agent-1",
        role=AgentRole.WORKER,
        system_prompt="You are a swarm agent. Discover peers and collaborate.",
    ),
    AgentConfig(
        name="swarm-agent-2",
        role=AgentRole.WORKER,
        system_prompt="You are a swarm agent. Handle incoming tasks and handoff when needed.",
    ),
    AgentConfig(
        name="swarm-agent-3",
        role=AgentRole.REVIEWER,
        system_prompt="You are a reviewer agent. Review outputs from worker agents.",
    ),
]

workflow = WorkflowDefinition(
    name="swarm-collaboration",
    description="Coordinate to solve the problem as a team",
    topology=WorkflowTopology.SWARM,
    agents=agents,
    timeout=600,
)
```

### Swarm Behavior

1. Each agent joins the swarm and announces its presence with capabilities
2. Agents discover peers via `list_agents()` on the message bus
3. Agents receive `TASK` and `HANDOFF` messages autonomously
4. Each agent handles up to 3 tasks before exiting
5. Agents can hand off subtasks to peers they discover

### Swarm Announcement Message

```json
{
    "type": "notification",
    "content": {
        "event": "joined_swarm",
        "agent_name": "swarm-agent-1",
        "capabilities": "worker"
    }
}
```

---

## Error Handling and Retries

### Automatic Retry

Set `auto_retry=True` and `max_retries=N` on the workflow definition:

```python
workflow = WorkflowDefinition(
    name="resilient-pipeline",
    description="Task that may need retries",
    topology=WorkflowTopology.SEQUENTIAL,
    agents=agents,
    auto_retry=True,
    max_retries=3,
)
```

### Workflow Status Tracking

| Status | Description |
|--------|-------------|
| `pending` | Workflow created but not yet started |
| `running` | Workflow is currently executing |
| `partial` | Some agents completed, others pending |
| `completed` | All agents finished successfully |
| `failed` | One or more agents failed |
| `cancelled` | Workflow was manually cancelled |

### Handling Timeouts

```python
workflow = WorkflowDefinition(
    name="long-running-task",
    description="Task that may take time",
    topology=WorkflowTopology.SEQUENTIAL,
    agents=agents,
    timeout=7200,  # 2 hours
)
```

### Cancelling a Running Workflow

```python
# Via API
await client.post(f"/api/v1/workflows/executions/{execution_id}/cancel")

# Via SDK
await client.workflows.cancel(execution_id)
```

---

## Monitoring Workflow Execution

### Get Execution Status

```python
# Via API
response = await client.get(f"/api/v1/workflows/executions/{execution_id}")
execution = response.json()

print(f"Status: {execution['status']}")
print(f"Current Step: {execution['current_step']}/{execution['total_steps']}")
print(f"Errors: {execution['errors']}")
```

### List All Active Executions

```python
response = await client.get("/api/v1/workflows/executions")
for exec_data in response.json()["executions"]:
    print(f"{exec_data['execution_id']}: {exec_data['status']}")
```

### WebSocket Streaming

Monitor workflow progress in real-time via WebSocket:

```python
import websockets
import json

async with websockets.connect("ws://localhost:8000/ws/monitor") as ws:
    async for msg in ws:
        data = json.loads(msg)
        print(f"[{data['type']}] {data['sender']}: {data['content']}")
```

---

## Best Practices

1. **Start with Sequential**: Begin with sequential workflows, then optimize with parallel/DAG as needed
2. **Set appropriate timeouts**: Consider each agent's expected processing time
3. **Use retries for transient failures**: Network calls and API errors are common
4. **Monitor execution status**: Track active executions and clean up stale ones
5. **Use descriptive agent names**: Makes results and logs more readable
6. **Leverage system prompts**: Each agent should have clear, focused instructions
7. **Test topologies independently**: Verify each topology with simple mock agents first
