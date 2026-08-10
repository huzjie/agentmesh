# TypeScript SDK Guide

Browser and Node client for the AgentMesh REST + WebSocket API.

> **Status.** [`sdk/typescript/`](../../sdk/typescript/) is a scaffold — `src/` is currently empty and no package is published. This guide gives you a complete, dependency-free client you can drop into any project today. When `@agentmesh/sdk` ships it will expose the same surface, so code written against this guide will port directly.

## Installation

### Option A — copy the client (works now)

Save the [full client](#full-client) below as `agentmesh.ts` in your project. It needs only `fetch` and `WebSocket`:

* Browsers — built in.
* Node 18+ — built in (`--experimental-websocket` on Node 18/20 for `WebSocket`, native from Node 22).
* Node with older runtimes — `npm install undici ws` and import them.

### Option B — the published package (once available)

```bash
npm install @agentmesh/sdk
# or
pnpm add @agentmesh/sdk
```

```ts
import { AgentMeshClient } from "@agentmesh/sdk";
```

## Quick start

```ts
import { AgentMeshClient } from "./agentmesh";

const mesh = new AgentMeshClient({ baseUrl: "http://localhost:8000" });

const health = await mesh.health();
console.log(health.status, health.version);
// healthy 1.0.0

const agent = await mesh.agents.create({
  name: "Researcher",
  role: "worker",
  provider: "openai",
  model: "gpt-5.6-luna",
  system_prompt: "You research topics and return structured findings.",
});
console.log(agent.agent_id);
```

## Types

Mirrors `src/agentmesh/core/models.py`.

```ts
export type AgentRole = "orchestrator" | "worker" | "reviewer" | "observer";

export type AgentStatus =
  | "idle" | "running" | "waiting" | "completed"
  | "failed" | "paused" | "terminated";

export type MessageType =
  | "task" | "result" | "query" | "response"
  | "notification" | "heartbeat" | "handoff" | "error";

export type MessagePriority = "low" | "normal" | "high" | "critical";

export type WorkflowTopology = "sequential" | "parallel" | "dag" | "router" | "swarm";

export type WorkflowStatus =
  | "pending" | "running" | "partial" | "completed" | "failed" | "cancelled";

export type SandboxType = "docker" | "process" | "kubernetes" | "remote";

export interface ToolDefinition {
  name: string;
  description: string;
  parameters?: Record<string, unknown>;
  required_permissions?: string[];
  timeout?: number;
  max_retries?: number;
}

export interface AgentConfig {
  agent_id?: string;
  name: string;
  role?: AgentRole;
  system_prompt?: string;
  model?: string;
  provider?: string;
  temperature?: number;
  max_tokens?: number;
  tools?: ToolDefinition[];
  memory_enabled?: boolean;
  sandbox_type?: SandboxType;
  permissions?: string[];
  metadata?: Record<string, unknown>;
}

export interface WorkflowDefinition {
  workflow_id?: string;
  name: string;
  description?: string;
  topology?: WorkflowTopology;
  agents?: AgentConfig[];
  edges?: Array<{ from: string; to: string }>;
  conditions?: Record<string, string>;
  timeout?: number;
  auto_retry?: boolean;
  max_retries?: number;
  metadata?: Record<string, unknown>;
}

export interface ExecutionResult {
  execution_id: string;
  status: WorkflowStatus;
  results: Record<string, unknown>;
  errors: string[];
  duration: number;
}

export interface MessageFrame {
  type: MessageType;
  sender: string;
  content: unknown;
  message_id: string;
  timestamp: string;
}

export interface HealthResponse {
  status: string;
  version: string;
  timestamp: string;
  message_bus: number;
}

export class AgentMeshError extends Error {
  constructor(
    message: string,
    readonly status: number,
    readonly code?: string,
    readonly details?: Record<string, unknown>,
  ) {
    super(message);
    this.name = "AgentMeshError";
  }
}
```

## Full client

```ts
export interface ClientOptions {
  baseUrl?: string;
  apiKey?: string;
  bearerToken?: string;
  timeoutMs?: number;
  fetchImpl?: typeof fetch;
}

export class AgentMeshClient {
  private readonly baseUrl: string;
  private readonly headers: Record<string, string>;
  private readonly timeoutMs: number;
  private readonly doFetch: typeof fetch;

  readonly agents: AgentsApi;
  readonly sessions: SessionsApi;
  readonly workflows: WorkflowsApi;
  readonly messages: MessagesApi;
  readonly providers: ProvidersApi;
  readonly tools: ToolsApi;
  readonly audit: AuditApi;

  constructor(opts: ClientOptions = {}) {
    this.baseUrl = (opts.baseUrl ?? "http://localhost:8000").replace(/\/+$/, "");
    this.timeoutMs = opts.timeoutMs ?? 60_000;
    this.doFetch = opts.fetchImpl ?? fetch;
    this.headers = { "Content-Type": "application/json" };
    if (opts.apiKey) this.headers["X-API-Key"] = opts.apiKey;
    if (opts.bearerToken) this.headers["Authorization"] = `Bearer ${opts.bearerToken}`;

    this.agents = new AgentsApi(this);
    this.sessions = new SessionsApi(this);
    this.workflows = new WorkflowsApi(this);
    this.messages = new MessagesApi(this);
    this.providers = new ProvidersApi(this);
    this.tools = new ToolsApi(this);
    this.audit = new AuditApi(this);
  }

  /** @internal */
  async request<T>(
    method: string,
    path: string,
    init: { body?: unknown; query?: Record<string, string | number | undefined> } = {},
  ): Promise<T> {
    const url = new URL(this.baseUrl + path);
    for (const [k, v] of Object.entries(init.query ?? {})) {
      if (v !== undefined) url.searchParams.set(k, String(v));
    }

    const controller = new AbortController();
    const timer = setTimeout(() => controller.abort(), this.timeoutMs);

    try {
      const res = await this.doFetch(url.toString(), {
        method,
        headers: this.headers,
        body: init.body === undefined ? undefined : JSON.stringify(init.body),
        signal: controller.signal,
      });

      const text = await res.text();
      const payload = text ? JSON.parse(text) : null;

      if (!res.ok) {
        throw new AgentMeshError(
          payload?.message ?? payload?.detail ?? res.statusText,
          res.status,
          payload?.error,
          payload?.details,
        );
      }
      return payload as T;
    } finally {
      clearTimeout(timer);
    }
  }

  health(): Promise<HealthResponse> {
    return this.request("GET", "/health");
  }

  ready(): Promise<{ ready: boolean; checks: Record<string, boolean> }> {
    return this.request("GET", "/health/ready");
  }

  metrics(): Promise<Record<string, number | string>> {
    return this.request("GET", "/metrics");
  }

  /** Open a message stream for a session. */
  stream(sessionId: string, handlers: StreamHandlers): AgentMeshStream {
    const wsBase = this.baseUrl.replace(/^http/, "ws");
    return new AgentMeshStream(`${wsBase}/ws/${encodeURIComponent(sessionId)}`, handlers);
  }
}

class AgentsApi {
  constructor(private readonly c: AgentMeshClient) {}

  create(config: AgentConfig): Promise<{ agent_id: string; name: string; status: string }> {
    return this.c.request("POST", "/api/v1/agents", { body: config });
  }

  list(): Promise<{ agents: Array<{ agent_id: string; name: string; role: AgentRole; model: string; status: string }>; total: number }> {
    return this.c.request("GET", "/api/v1/agents");
  }

  get(agentId: string): Promise<AgentConfig> {
    return this.c.request("GET", `/api/v1/agents/${encodeURIComponent(agentId)}`);
  }

  delete(agentId: string): Promise<{ status: string; agent_id: string }> {
    return this.c.request("DELETE", `/api/v1/agents/${encodeURIComponent(agentId)}`);
  }
}

class SessionsApi {
  constructor(private readonly c: AgentMeshClient) {}

  list(): Promise<{ sessions: Array<{ session_id: string; agent_id: string; status: AgentStatus; created_at: string; last_active: string }>; total: number }> {
    return this.c.request("GET", "/api/v1/sessions");
  }

  listPeers(sessionId: string): Promise<{ peers: Array<{ session_id: string; agent_id: string; status: AgentStatus }>; total: number }> {
    return this.c.request("GET", `/api/v1/sessions/${encodeURIComponent(sessionId)}/peers`);
  }
}

class WorkflowsApi {
  constructor(private readonly c: AgentMeshClient) {}

  create(def: WorkflowDefinition): Promise<{ workflow_id: string; name: string; topology: WorkflowTopology }> {
    return this.c.request("POST", "/api/v1/workflows", { body: def });
  }

  /** The full definition must be sent — the server does not persist it between calls. */
  execute(workflowId: string, def: WorkflowDefinition): Promise<ExecutionResult> {
    return this.c.request("POST", `/api/v1/workflows/${encodeURIComponent(workflowId)}/execute`, { body: def });
  }

  listExecutions(): Promise<{ executions: Array<{ execution_id: string; workflow_id: string; status: WorkflowStatus; started_at: string | null; current_step: number; total_steps: number }>; total: number }> {
    return this.c.request("GET", "/api/v1/workflows/executions");
  }

  getExecution(executionId: string): Promise<Record<string, unknown>> {
    return this.c.request("GET", `/api/v1/workflows/executions/${encodeURIComponent(executionId)}`);
  }

  cancel(executionId: string): Promise<{ status: string; execution_id: string }> {
    return this.c.request("POST", `/api/v1/workflows/executions/${encodeURIComponent(executionId)}/cancel`);
  }
}

class MessagesApi {
  constructor(private readonly c: AgentMeshClient) {}

  send(message: {
    message_type: MessageType;
    sender_id: string;
    receiver_id?: string | null;
    content: unknown;
    priority?: MessagePriority;
    session_id?: string;
    workflow_id?: string;
    correlation_id?: string;
    reply_to?: string;
    ttl?: number;
  }): Promise<{ message_id: string; status: string }> {
    return this.c.request("POST", "/api/v1/messages", { body: message });
  }

  /** Scalars travel as query parameters; only `content` is the JSON body. */
  handoff(args: {
    fromSession: string;
    toSession: string;
    content: Record<string, unknown>;
    contextSummary?: string;
  }): Promise<{ message_id: string; status: string }> {
    return this.c.request("POST", "/api/v1/messages/handoff", {
      query: {
        from_session: args.fromSession,
        to_session: args.toSession,
        context_summary: args.contextSummary ?? "",
      },
      body: args.content,
    });
  }
}

class ProvidersApi {
  constructor(private readonly c: AgentMeshClient) {}

  list(): Promise<{ providers: string[]; total: number }> {
    return this.c.request("GET", "/api/v1/providers");
  }

  chat(
    provider: string,
    messages: Array<{ role: string; content: string }>,
    opts: { model?: string; temperature?: number; maxTokens?: number } = {},
  ): Promise<{ content: string; model: string; provider: string; usage: Record<string, number>; finish_reason: string }> {
    return this.c.request("POST", `/api/v1/providers/${encodeURIComponent(provider)}/chat`, {
      query: {
        model: opts.model,
        temperature: opts.temperature,
        max_tokens: opts.maxTokens,
      },
      body: messages,
    });
  }
}

class ToolsApi {
  constructor(private readonly c: AgentMeshClient) {}

  list(): Promise<{ tools: Array<{ name: string; description: string }>; total: number }> {
    return this.c.request("GET", "/api/v1/tools");
  }

  execute(name: string, params: Record<string, unknown>): Promise<{ tool: string; result: unknown }> {
    return this.c.request("POST", `/api/v1/tools/${encodeURIComponent(name)}/execute`, { body: params });
  }
}

class AuditApi {
  constructor(private readonly c: AgentMeshClient) {}

  list(filters: { subject?: string; action?: string; limit?: number } = {}): Promise<{
    entries: Array<{ timestamp: string; action: string; subject: string; resource: string; details: Record<string, unknown>; result: string }>;
    total: number;
  }> {
    return this.c.request("GET", "/api/v1/audit", { query: filters });
  }
}
```

## Streaming

```ts
export interface StreamHandlers {
  onFrame: (frame: MessageFrame) => void;
  onState?: (state: "open" | "retrying" | "closed") => void;
  maxBackoffMs?: number;
}

export class AgentMeshStream {
  private ws?: WebSocket;
  private attempt = 0;
  private stopped = false;
  private readonly seen: string[] = [];

  constructor(private readonly url: string, private readonly handlers: StreamHandlers) {
    this.connect();
  }

  private connect(): void {
    this.ws = new WebSocket(this.url);

    this.ws.onopen = () => {
      this.attempt = 0;
      this.handlers.onState?.("open");
    };

    this.ws.onmessage = (event: MessageEvent) => {
      const frame = JSON.parse(String(event.data)) as MessageFrame;
      if (this.seen.includes(frame.message_id)) return;
      this.seen.push(frame.message_id);
      if (this.seen.length > 100) this.seen.shift();
      this.handlers.onFrame(frame);
    };

    this.ws.onerror = () => this.ws?.close();

    this.ws.onclose = () => {
      if (this.stopped) {
        this.handlers.onState?.("closed");
        return;
      }
      this.handlers.onState?.("retrying");
      const ceiling = this.handlers.maxBackoffMs ?? 30_000;
      const base = Math.min(1000 * 2 ** this.attempt, ceiling);
      this.attempt += 1;
      setTimeout(() => this.connect(), base * (0.8 + Math.random() * 0.4));
    };
  }

  close(): void {
    this.stopped = true;
    this.ws?.close(1000, "client shutdown");
  }
}
```

Usage:

```ts
const stream = mesh.stream("ui-dashboard-1", {
  onFrame: (f) => console.log(`[${f.type}] ${f.sender}`, f.content),
  onState: (s) => console.log("connection:", s),
});

// later
stream.close();
```

Frame schema and reconnect semantics: [websocket.md](../api/websocket.md). The server destroys the session queue on disconnect, so re-sync via REST after `"open"` follows a `"retrying"`.

## Examples

### Run a sequential workflow

```ts
const agents: AgentConfig[] = [
  {
    agent_id: "agent-researcher01",
    name: "Researcher",
    role: "worker",
    provider: "openai",
    model: "gpt-5.6-luna",
    system_prompt: "Gather facts and return bullet points.",
    temperature: 0.2,
  },
  {
    agent_id: "agent-writer0001",
    name: "Writer",
    role: "worker",
    provider: "anthropic",
    model: "claude-sonnet-5",
    system_prompt: "Turn bullet points into a brief.",
    temperature: 0.7,
  },
];

const definition: WorkflowDefinition = {
  name: "Content Pipeline",
  description: "Research a topic then write it up",
  topology: "sequential",
  agents,
  timeout: 900,
};

const created = await mesh.workflows.create(definition);
const run = await mesh.workflows.execute(created.workflow_id, {
  ...definition,
  workflow_id: created.workflow_id,
});

console.log(run.status, `${run.duration.toFixed(2)}s`);
for (const [agentId, output] of Object.entries(run.results)) {
  console.log(agentId, output);
}
```

### DAG with dependencies

```ts
await mesh.workflows.execute(workflowId, {
  ...definition,
  workflow_id: workflowId,
  topology: "dag",
  edges: [
    { from: "agent-researcher01", to: "agent-writer0001" },
    { from: "agent-researcher01", to: "agent-factcheck01" },
    { from: "agent-writer0001", to: "agent-reviewer001" },
    { from: "agent-factcheck01", to: "agent-reviewer001" },
  ],
});
```

### Peer discovery and handoff

```ts
const { peers } = await mesh.sessions.listPeers("sess-6b0f4ad91e27");
const target = peers.find((p) => p.status === "idle");

if (target) {
  await mesh.messages.handoff({
    fromSession: "sess-6b0f4ad91e27",
    toSession: target.session_id,
    content: { task: "Continue the analysis", findings: ["a", "b"] },
    contextSummary: "Research phase complete; 12 sources gathered.",
  });
}
```

### Direct provider chat

```ts
const reply = await mesh.providers.chat(
  "deepseek",
  [
    { role: "system", content: "You are terse." },
    { role: "user", content: "Name three ways to scale a message bus." },
  ],
  { model: "deepseek-v4-flash", temperature: 0.2 },
);
console.log(reply.content, reply.usage);
```

### React hook

```tsx
import { useEffect, useRef, useState } from "react";

export function useAgentMeshStream(sessionId: string, baseUrl = "http://localhost:8000") {
  const [frames, setFrames] = useState<MessageFrame[]>([]);
  const [state, setState] = useState<"open" | "retrying" | "closed">("retrying");
  const streamRef = useRef<AgentMeshStream>();

  useEffect(() => {
    const mesh = new AgentMeshClient({ baseUrl });
    streamRef.current = mesh.stream(sessionId, {
      onFrame: (f) => setFrames((prev) => [...prev.slice(-199), f]),
      onState: setState,
    });
    return () => streamRef.current?.close();
  }, [sessionId, baseUrl]);

  return { frames, state };
}
```

Matches the pattern used by the bundled dashboard components in [`src/agentmesh/web/src/components/`](../../src/agentmesh/web/src/components/) (`MessageLog.tsx`, `WebSocketStatus.tsx`).

## Error handling

```ts
import { AgentMeshError } from "./agentmesh";

try {
  await mesh.agents.get("agent-missing");
} catch (err) {
  if (err instanceof AgentMeshError) {
    if (err.status === 404) {
      console.warn("no such agent");
    } else if (err.code === "RATE_LIMIT_ERROR") {
      const retryAfter = Number(err.details?.retry_after ?? 60);
      await new Promise((r) => setTimeout(r, retryAfter * 1000));
    } else {
      console.error(err.code, err.message, err.details);
    }
  } else {
    throw err;
  }
}
```

Domain errors return HTTP 400 with `{ error, message, details }`; the client maps `error` to `AgentMeshError.code`.

## CORS

Browser apps must be listed in `server.cors_origins`. Defaults are `http://localhost:3000` and `http://localhost:5173`:

```yaml
server:
  cors_origins:
    - "http://localhost:5173"
    - "https://dashboard.example.com"
```

```bash
export AGENTMESH_SERVER__CORS_ORIGINS='["https://dashboard.example.com"]'
```

The middleware sets `allow_credentials=True`, so `"*"` will not work — list real origins.

## Related

- [SDK Overview](../api/sdk.md)
- [Python SDK Guide](sdk-python.md)
- [WebSocket API](../api/websocket.md)
- [REST API Reference](../api/reference.md)
