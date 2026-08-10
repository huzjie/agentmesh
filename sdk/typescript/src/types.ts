/**
 * AgentMesh TypeScript SDK — type definitions.
 * Mirrors the Python SDK models (see src/agentmesh/core/models.py).
 */

/** Agent execution status */
export type AgentStatus = "idle" | "running" | "completed" | "failed";

/** Workflow execution status */
export type WorkflowStatus = "pending" | "running" | "completed" | "failed" | "cancelled";

/** Supported orchestration topologies */
export enum Topology {
  Sequential = "sequential",
  Parallel = "parallel",
  Hierarchical = "hierarchical",
  Debate = "debate",
  Reducer = "reducer",
}

/** LLM provider identifiers */
export type ProviderName =
  | "openai"
  | "gemini"
  | "qwen"
  | "zhipu"
  | "kimi"
  | "minimax"
  | "ollama"
  | "custom";

/** An AI agent managed by AgentMesh */
export interface Agent {
  id: string;
  name: string;
  role?: string;
  system_prompt?: string;
  provider: ProviderName;
  model: string;
  status: AgentStatus;
  tools: string[];
  created_at: string;
  updated_at?: string;
}

/** A workflow (DAG) composed of agent steps */
export interface Workflow {
  id: string;
  name: string;
  description?: string;
  topology: Topology;
  steps: WorkflowStep[];
  status: WorkflowStatus;
  created_at: string;
}

/** A single step inside a workflow */
export interface WorkflowStep {
  id: string;
  agent_id: string;
  input?: string;
  depends_on?: string[];
  output?: string;
}

/** A cross-session message between agents */
export interface Message {
  id: string;
  thread_id: string;
  from_agent: string;
  to_agent: string;
  topic?: string;
  content: string;
  created_at: string;
}

/** A tool registered in the ToolRegistry */
export interface ToolInfo {
  name: string;
  description: string;
  parameters: Record<string, unknown>;
  required_permissions: string[];
}

/** Dashboard metrics snapshot */
export interface Metrics {
  agents_total: number;
  agents_running: number;
  workflows_total: number;
  workflows_completed: number;
  messages_total: number;
  tools_total: number;
  uptime_seconds: number;
  requests_total: number;
  tokens_total: number;
  [key: string]: number;
}

/** Options accepted when creating an agent */
export interface CreateAgentOptions {
  name: string;
  role?: string;
  system_prompt?: string;
  provider?: ProviderName;
  model?: string;
  tools?: string[];
}

/** Options accepted when creating a workflow */
export interface CreateWorkflowOptions {
  name: string;
  description?: string;
  topology?: Topology;
  steps: WorkflowStep[];
}

/** Result returned when an agent runs */
export interface RunResult {
  agent_id: string;
  run_id: string;
  status: AgentStatus;
  output?: string;
  error?: string;
  duration_ms?: number;
}
