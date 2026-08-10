/**
 * Application-wide constants: endpoints, routes, polling intervals,
 * select options and status colour maps.
 */

import type {
  AgentRole,
  AgentStatus,
  BadgeStatus,
  Topology,
  WorkflowStatus,
} from './types';

/* ------------------------------------------------------------------ */
/* Transport                                                           */
/* ------------------------------------------------------------------ */

/** REST prefix — proxied to http://localhost:8000 by vite in dev. */
export const API_BASE = '/api/v1';

/** WebSocket path — proxied to ws://localhost:8000 by vite in dev. */
export const WS_PATH = '/ws';

export const TOKEN_STORAGE_KEY = 'agentmesh.auth.token';
export const USER_STORAGE_KEY = 'agentmesh.auth.user';
export const EXPIRY_STORAGE_KEY = 'agentmesh.auth.expires';

/** Request timeout for REST calls, in milliseconds. */
export const REQUEST_TIMEOUT = 30_000;

/* ------------------------------------------------------------------ */
/* Polling                                                             */
/* ------------------------------------------------------------------ */

export const POLL_INTERVALS = {
  /** Dashboard tiles / health. */
  metrics: 5_000,
  /** Agent + session lists. */
  agents: 8_000,
  /** Workflow execution list. */
  workflows: 5_000,
  /** Active execution status. */
  execution: 2_000,
  /** Message threads (WebSocket is preferred, this is the fallback). */
  messages: 4_000,
} as const;

/* ------------------------------------------------------------------ */
/* Routes                                                              */
/* ------------------------------------------------------------------ */

export const ROUTES = {
  dashboard: '/',
  agents: '/agents',
  agentDetail: '/agents/:agentId',
  workflows: '/workflows',
  workflowDetail: '/workflows/:workflowId',
  messages: '/messages',
  tools: '/tools',
  settings: '/settings',
  notFound: '*',
} as const;

/** Builders for parameterised routes. */
export const routeTo = {
  agentDetail: (agentId: string) => `/agents/${encodeURIComponent(agentId)}`,
  workflowDetail: (workflowId: string) => `/workflows/${encodeURIComponent(workflowId)}`,
  messagesForSession: (sessionId: string) =>
    `/messages?session=${encodeURIComponent(sessionId)}`,
};

/* ------------------------------------------------------------------ */
/* Select options                                                      */
/* ------------------------------------------------------------------ */

export interface SelectOption<T extends string = string> {
  value: T;
  label: string;
  description?: string;
}

export const TOPOLOGY_OPTIONS: SelectOption<Topology>[] = [
  {
    value: 'sequential',
    label: 'Sequential',
    description: 'Agents run one after another, output feeds the next step',
  },
  {
    value: 'parallel',
    label: 'Parallel',
    description: 'All agents run concurrently on the same input',
  },
  {
    value: 'dag',
    label: 'DAG',
    description: 'Directed acyclic graph with explicit dependency edges',
  },
  {
    value: 'router',
    label: 'Router',
    description: 'A dispatcher agent picks the downstream branch',
  },
  {
    value: 'swarm',
    label: 'Swarm',
    description: 'Peer agents negotiate and hand off freely',
  },
];

export const AGENT_ROLE_OPTIONS: SelectOption<AgentRole>[] = [
  { value: 'worker', label: 'Worker', description: 'Executes assigned tasks' },
  { value: 'orchestrator', label: 'Orchestrator', description: 'Plans and dispatches work' },
  { value: 'reviewer', label: 'Reviewer', description: 'Validates other agents output' },
  { value: 'observer', label: 'Observer', description: 'Read-only monitoring agent' },
];

export const PROVIDER_OPTIONS: SelectOption[] = [
  { value: 'openai', label: 'OpenAI' },
  { value: 'anthropic', label: 'Anthropic' },
  { value: 'deepseek', label: 'DeepSeek' },
  { value: 'gemini', label: 'Gemini' },
  { value: 'qwen', label: 'Qwen' },
  { value: 'kimi', label: 'Kimi' },
  { value: 'zhipu', label: 'Zhipu' },
  { value: 'minimax', label: 'MiniMax' },
  { value: 'ollama', label: 'Local (Ollama)' },
];

/* ------------------------------------------------------------------ */
/* Status colours                                                      */
/* ------------------------------------------------------------------ */

export interface StatusStyle {
  /** Text colour utility. */
  text: string;
  /** Background utility (light + dark). */
  bg: string;
  /** Solid dot colour utility. */
  dot: string;
  label: string;
}

export const AGENT_STATUS_COLORS: Record<AgentStatus, StatusStyle> = {
  idle: {
    text: 'text-gray-500',
    bg: 'bg-gray-100 dark:bg-gray-800',
    dot: 'bg-gray-400',
    label: 'Idle',
  },
  running: {
    text: 'text-blue-500',
    bg: 'bg-blue-50 dark:bg-blue-900/30',
    dot: 'bg-blue-500 animate-pulse',
    label: 'Running',
  },
  waiting: {
    text: 'text-amber-500',
    bg: 'bg-amber-50 dark:bg-amber-900/30',
    dot: 'bg-amber-500',
    label: 'Waiting',
  },
  completed: {
    text: 'text-green-500',
    bg: 'bg-green-50 dark:bg-green-900/30',
    dot: 'bg-green-500',
    label: 'Completed',
  },
  failed: {
    text: 'text-red-500',
    bg: 'bg-red-50 dark:bg-red-900/30',
    dot: 'bg-red-500',
    label: 'Failed',
  },
  paused: {
    text: 'text-orange-500',
    bg: 'bg-orange-50 dark:bg-orange-900/30',
    dot: 'bg-orange-500',
    label: 'Paused',
  },
  terminated: {
    text: 'text-gray-400',
    bg: 'bg-gray-100 dark:bg-gray-800',
    dot: 'bg-gray-300',
    label: 'Terminated',
  },
};

export const WORKFLOW_STATUS_COLORS: Record<WorkflowStatus, StatusStyle> = {
  pending: {
    text: 'text-yellow-600',
    bg: 'bg-yellow-50 dark:bg-yellow-900/30',
    dot: 'bg-yellow-500',
    label: 'Pending',
  },
  running: {
    text: 'text-green-600',
    bg: 'bg-green-50 dark:bg-green-900/30',
    dot: 'bg-green-500 animate-pulse',
    label: 'Running',
  },
  partial: {
    text: 'text-amber-600',
    bg: 'bg-amber-50 dark:bg-amber-900/30',
    dot: 'bg-amber-500',
    label: 'Partial',
  },
  completed: {
    text: 'text-blue-600',
    bg: 'bg-blue-50 dark:bg-blue-900/30',
    dot: 'bg-blue-500',
    label: 'Completed',
  },
  failed: {
    text: 'text-red-600',
    bg: 'bg-red-50 dark:bg-red-900/30',
    dot: 'bg-red-500',
    label: 'Failed',
  },
  cancelled: {
    text: 'text-gray-500',
    bg: 'bg-gray-50 dark:bg-gray-800',
    dot: 'bg-gray-400',
    label: 'Cancelled',
  },
};

/** Colour used for the four `<StatusBadge />` states. */
export const BADGE_STATUS_COLORS: Record<BadgeStatus, string> = {
  idle: 'text-gray-500',
  running: 'text-blue-500',
  completed: 'text-green-500',
  failed: 'text-red-500',
};

/** Node accent colours reused by the workflow graph legends. */
export const TOPOLOGY_ACCENT: Record<Topology, string> = {
  sequential: '#3b82f6',
  parallel: '#8b5cf6',
  dag: '#06b6d4',
  router: '#f59e0b',
  swarm: '#10b981',
};

/* ------------------------------------------------------------------ */
/* Misc                                                                */
/* ------------------------------------------------------------------ */

export const DEFAULT_PAGE_SIZE = 20;

export const MESSAGE_TYPE_LABELS: Record<string, string> = {
  task: 'Task',
  result: 'Result',
  query: 'Query',
  response: 'Response',
  notification: 'Notification',
  heartbeat: 'Heartbeat',
  handoff: 'Handoff',
  error: 'Error',
};
