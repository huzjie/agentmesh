# @agentmesh/sdk — TypeScript SDK for AgentMesh

Official TypeScript client for [AgentMesh](https://github.com/huzjie/agentmesh) — the enterprise multi-agent cross-session orchestration platform.

## Install

```bash
npm install @agentmesh/sdk
```

## Quick Start

```typescript
import { AgentMeshClient, Topology } from "@agentmesh/sdk";

const client = new AgentMeshClient("http://localhost:8000", "your-api-key");

async function main() {
  // 1. Create an agent
  const researcher = await client.createAgent({
    name: "researcher",
    role: "Research analyst",
    system_prompt: "You are a research analyst. Answer with facts and sources.",
    provider: "openai",
    model: "gpt-4o",
  });

  // 2. Run it
  const result = await client.runAgent(researcher.id, "Summarize the state of multi-agent AI in 2026");
  console.log("Agent output:", result.output);

  // 3. Create and run a workflow
  const wf = await client.createWorkflow({
    name: "research-pipeline",
    topology: Topology.Sequential,
    steps: [
      { id: "s1", agent_id: researcher.id, input: "Gather facts about X" },
    ],
  });
  await client.runWorkflow(wf.id);

  // 4. Cross-session message between agents
  const msg = await client.sendMessage(researcher.id, "writer", "Here are the facts: ...");
  console.log("Message sent:", msg.id);

  // 5. Metrics
  const metrics = await client.getMetrics();
  console.log("Agents running:", metrics.agents_running);
}

main().catch(console.error);
```

## API

| Method | Description |
|---|---|
| `listAgents()` / `createAgent(opts)` / `getAgent(id)` / `runAgent(id)` / `deleteAgent(id)` | Agent lifecycle |
| `listWorkflows()` / `createWorkflow(opts)` / `getWorkflow(id)` / `runWorkflow(id)` | Workflow lifecycle |
| `sendMessage(from, to, content)` / `listMessages(thread)` | Cross-session messaging |
| `listTools()` / `executeTool(name, params)` | Tool registry |
| `getMetrics()` / `health()` | Observability |
| `connectSocket(path)` | Live WebSocket event stream |

## License

Apache-2.0
