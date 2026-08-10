/**
 * Shared domain types for the AgentMesh dashboard.
 *
 * These mirror the pydantic models declared in `agentmesh/core/models.py`.
 * The snake_case wire format is preserved on purpose so REST responses can be
 * consumed directly without an extra mapping layer.
 */

/* ------------------------------------------------------------------ */
/* Enum unions (mirror the python `str, Enum` definitions)             */
/* ------------------------------------------------------------------ */

export type AgentStatus =
  | 'idle'
  | 'running'
  | 'waiting'
  | 'completed'
  | 'failed'
  | 'paused'
  | 'terminated';

export type AgentRole = 'orchestrator' | 'worker' | 'reviewer' | 'observer';

export type MessageType =
  | 'task'
  | 'result'
  | 'query'
  | 'response'
  | 'notification'
  | 'heartbeat'
  | 'handoff'
  | 'error';

export type MessagePriority = 'low' | 'normal' | 'high' | 'critical';

/** Workflow topology kinds supported by the orchestrator. */
export type Topology = 'sequential' | 'parallel' | 'dag' | 'router' | 'swarm';

/** Alias kept for readability at call sites that talk about workflows. */
export type WorkflowTopology = Topology;

export type WorkflowStatus =
  | 'pending'
  | 'running'
  | 'partial'
  | 'completed'
  | 'failed'
  | 'cancelled';

export type SandboxType = 'docker' | 'process' | 'kubernetes' | 'remote';

/**
 * Narrow status union accepted by `<StatusBadge />`.
 * The backend exposes richer statuses, use `toBadgeStatus()` from
 * `utils/format` to project them onto this union.
 */
export type BadgeStatus = 'idle' | 'running' | 'completed' | 'failed';

/* ------------------------------------------------------------------ */
/* Tools                                                               */
/* ------------------------------------------------------------------ */

export interface Tool {
  name: string;
  description: string;
  parameters?: Record<string, unknown>;
  required_permissions?: string[];
  timeout?: number;
  max_retries?: number;
}

export interface ToolExecutionResult {
  tool: string;
  success: boolean;
  output: unknown;
  error?: string | null;
  duration_ms?: number;
}

/* ------------------------------------------------------------------ */
/* Agents                                                              */
/* ------------------------------------------------------------------ */

export interface Agent {
  agent_id: string;
  name: string;
  role: AgentRole;
  system_prompt?: string;
  model?: string;
  provider?: string;
  temperature?: number;
  max_tokens?: number;
  tools?: Tool[];
  memory_enabled?: boolean;
  sandbox_type?: SandboxType;
  permissions?: string[];
  /** Present on list endpoints that join the runtime state. */
  status?: AgentStatus;
  created_at?: string;
  metadata?: Record<string, unknown>;
}

export interface AgentState {
  agent_id: string;
  status: AgentStatus;
  current_task?: string | null;
  session_id?: string | null;
  started_at?: string | null;
  last_heartbeat?: string | null;
  tokens_used: number;
  tool_calls_count: number;
  errors_count: number;
  metadata?: Record<string, unknown>;
}

export interface CreateAgentInput {
  name: string;
  role: AgentRole;
  provider: string;
  model: string;
  system_prompt?: string;
  temperature?: number;
  max_tokens?: number;
  permissions?: string[];
}

export interface RunAgentInput {
  task: string;
  session_id?: string;
  stream?: boolean;
}

export interface RunAgentResult {
  agent_id: string;
  session_id: string;
  status: AgentStatus;
  output: string;
  tokens_used?: number;
  started_at?: string;
  completed_at?: string;
}

/* ------------------------------------------------------------------ */
/* Sessions & messages                                                 */
/* ------------------------------------------------------------------ */

export interface Session {
  session_id: string;
  agent_id: string;
  workflow_execution_id?: string | null;
  sandbox_id?: string | null;
  created_at: string;
  last_active: string;
  message_count: number;
  status: AgentStatus;
  peers: string[];
  metadata?: Record<string, unknown>;
}

export interface Message {
  message_id: string;
  message_type: MessageType;
  priority: MessagePriority;
  sender_id: string;
  receiver_id?: string | null;
  session_id?: string | null;
  workflow_id?: string | null;
  content: unknown;
  context_summary?: string | null;
  reply_to?: string | null;
  correlation_id?: string | null;
  created_at: string;
  expires_at?: string | null;
  metadata?: Record<string, unknown>;
}

export interface SendMessageInput {
  sender_id: string;
  receiver_id?: string;
  session_id?: string;
  workflow_id?: string;
  message_type?: MessageType;
  priority?: MessagePriority;
  content: string;
}

/**
 * View-model consumed by `<MessageLog />`.
 * `AgentMessage` (wire format) is projected onto this shape by
 * `toLogMessages()` in `utils/format`.
 */
export interface LogMessage {
  id: string;
  sender: string;
  role: 'user' | 'agent' | 'system';
  content: string;
  timestamp: string;
  status?: BadgeStatus;
}

/* ------------------------------------------------------------------ */
/* Workflows                                                           */
/* ------------------------------------------------------------------ */

export interface Workflow {
  workflow_id: string;
  name: string;
  description?: string;
  topology: Topology;
  agents?: Agent[];
  edges?: Array<Record<string, string>>;
  conditions?: Record<string, string>;
  timeout?: number;
  auto_retry?: boolean;
  max_retries?: number;
  metadata?: Record<string, unknown>;
}

export interface WorkflowExecution {
  execution_id: string;
  workflow_id: string;
  status: WorkflowStatus;
  started_at?: string | null;
  completed_at?: string | null;
  current_step: number;
  total_steps: number;
  results?: Record<string, unknown>;
  errors?: string[];
  agent_states?: Record<string, AgentState>;
  metadata?: Record<string, unknown>;
}

export interface WorkflowStepLog {
  step: number;
  agent_id: string;
  agent_name?: string;
  status: WorkflowStatus;
  started_at?: string | null;
  completed_at?: string | null;
  duration_ms?: number;
  output?: string;
  error?: string | null;
}

export interface CreateWorkflowInput {
  name: string;
  description?: string;
  topology: Topology;
  agent_ids: string[];
}

export interface RunWorkflowInput {
  input: string;
  context?: Record<string, unknown>;
}

/* ------------------------------------------------------------------ */
/* Graph view-models (structurally compatible with <WorkflowGraph />)  */
/* ------------------------------------------------------------------ */

export type GraphNodeType = 'agent' | 'tool' | 'gateway' | 'start' | 'end';

export interface GraphNode {
  id: string;
  label: string;
  type: GraphNodeType;
  status?: BadgeStatus;
}

export interface GraphEdge {
  id: string;
  source: string;
  target: string;
  label?: string;
}

/* ------------------------------------------------------------------ */
/* Metrics & health                                                    */
/* ------------------------------------------------------------------ */

export interface HealthResponse {
  status: string;
  message_bus?: number;
  version?: string;
  uptime?: number;
}

export interface Metrics {
  agents: number;
  sessions: number;
  workflows: number;
  messages: number;
  providers: number;
  tools: number;
  healthy: boolean;
  status: string;
  updated_at: string;
}

export interface MetricsPoint {
  time: string;
  agents: number;
  messages: number;
  workflows: number;
}

/* ------------------------------------------------------------------ */
/* Providers                                                           */
/* ------------------------------------------------------------------ */

export interface ProviderInfo {
  name: string;
  models?: string[];
  available?: boolean;
}

/* ------------------------------------------------------------------ */
/* REST envelopes                                                      */
/* ------------------------------------------------------------------ */

export interface AgentListResponse {
  agents: Agent[];
  total: number;
}

export interface SessionListResponse {
  sessions: Session[];
  total: number;
}

export interface MessageListResponse {
  messages: Message[];
  total: number;
}

export interface WorkflowListResponse {
  workflows: Workflow[];
  total: number;
}

export interface ExecutionListResponse {
  executions: WorkflowExecution[];
  total: number;
}

export interface ToolListResponse {
  tools: Tool[];
  total: number;
}

export interface ProviderListResponse {
  providers: ProviderInfo[];
  total: number;
}

export interface StepLogResponse {
  steps: WorkflowStepLog[];
  total: number;
}

/* ------------------------------------------------------------------ */
/* Auth                                                                */
/* ------------------------------------------------------------------ */

export interface AuthUser {
  id: string;
  username: string;
  roles: string[];
  email?: string;
}

export interface LoginInput {
  username: string;
  password: string;
}

export interface LoginResponse {
  access_token: string;
  token_type: string;
  expires_in?: number;
  user?: AuthUser;
}

export interface AuthSession {
  token: string;
  user: AuthUser | null;
  /** Epoch milliseconds; `null` when the token has no expiry. */
  expiresAt: number | null;
}
