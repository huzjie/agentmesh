/**
 * Typed REST client for the AgentMesh API.
 *
 * Thin `fetch` wrapper (no axios dependency in package.json) that adds:
 *  - JSON encode/decode
 *  - bearer token injection from `services/auth`
 *  - request timeouts via AbortController
 *  - a typed `ApiError`
 */

import { API_BASE, REQUEST_TIMEOUT } from '../utils/constants';
import { authHeader, clearSession } from './auth';
import type {
  Agent,
  AgentListResponse,
  AgentState,
  CreateAgentInput,
  CreateWorkflowInput,
  ExecutionListResponse,
  HealthResponse,
  Message,
  MessageListResponse,
  Metrics,
  ProviderListResponse,
  RunAgentInput,
  RunAgentResult,
  RunWorkflowInput,
  SendMessageInput,
  Session,
  SessionListResponse,
  StepLogResponse,
  Tool,
  ToolExecutionResult,
  ToolListResponse,
  Workflow,
  WorkflowExecution,
  WorkflowListResponse,
  WorkflowStepLog,
} from '../utils/types';

/* ------------------------------------------------------------------ */
/* Error                                                               */
/* ------------------------------------------------------------------ */

export class ApiError extends Error {
  readonly status: number;
  readonly url: string;
  readonly body: string;

  constructor(message: string, status: number, url: string, body = '') {
    super(message);
    this.name = 'ApiError';
    this.status = status;
    this.url = url;
    this.body = body;
  }

  get isNetworkError(): boolean {
    return this.status === 0;
  }

  get isNotFound(): boolean {
    return this.status === 404;
  }
}

/* ------------------------------------------------------------------ */
/* Core request helper                                                 */
/* ------------------------------------------------------------------ */

interface RequestOptions {
  method?: 'GET' | 'POST' | 'PUT' | 'PATCH' | 'DELETE';
  body?: unknown;
  query?: Record<string, string | number | boolean | undefined | null>;
  signal?: AbortSignal;
  timeout?: number;
  headers?: Record<string, string>;
}

function buildUrl(path: string, query?: RequestOptions['query']): string {
  const url = `${API_BASE}${path.startsWith('/') ? path : `/${path}`}`;
  if (!query) return url;

  const params = new URLSearchParams();
  for (const [key, value] of Object.entries(query)) {
    if (value === undefined || value === null || value === '') continue;
    params.append(key, String(value));
  }
  const qs = params.toString();
  return qs ? `${url}?${qs}` : url;
}

export async function request<T>(path: string, options: RequestOptions = {}): Promise<T> {
  const {
    method = 'GET',
    body,
    query,
    signal,
    timeout = REQUEST_TIMEOUT,
    headers = {},
  } = options;

  const url = buildUrl(path, query);
  const controller = new AbortController();
  const timer = window.setTimeout(() => controller.abort(), timeout);

  // Forward an externally supplied abort signal onto our controller.
  const forwardAbort = () => controller.abort();
  signal?.addEventListener('abort', forwardAbort);

  try {
    const res = await fetch(url, {
      method,
      signal: controller.signal,
      headers: {
        Accept: 'application/json',
        ...(body !== undefined ? { 'Content-Type': 'application/json' } : {}),
        ...authHeader(),
        ...headers,
      },
      body: body !== undefined ? JSON.stringify(body) : undefined,
    });

    if (res.status === 401) {
      clearSession();
      throw new ApiError('Unauthorized', 401, url);
    }

    if (!res.ok) {
      const text = await res.text().catch(() => '');
      let message = `${method} ${url} failed with ${res.status}`;
      try {
        const parsed = JSON.parse(text) as { detail?: string; message?: string };
        message = parsed.detail || parsed.message || message;
      } catch {
        if (text) message = text;
      }
      throw new ApiError(message, res.status, url, text);
    }

    if (res.status === 204) return undefined as T;

    const text = await res.text();
    if (!text) return undefined as T;
    return JSON.parse(text) as T;
  } catch (error) {
    if (error instanceof ApiError) throw error;
    if (error instanceof DOMException && error.name === 'AbortError') {
      throw new ApiError(`Request timed out after ${timeout}ms`, 0, url);
    }
    throw new ApiError((error as Error).message || 'Network error', 0, url);
  } finally {
    window.clearTimeout(timer);
    signal?.removeEventListener('abort', forwardAbort);
  }
}

const get = <T>(path: string, query?: RequestOptions['query'], signal?: AbortSignal) =>
  request<T>(path, { method: 'GET', query, signal });

const post = <T>(path: string, body?: unknown, signal?: AbortSignal) =>
  request<T>(path, { method: 'POST', body, signal });

const patch = <T>(path: string, body?: unknown, signal?: AbortSignal) =>
  request<T>(path, { method: 'PATCH', body, signal });

const del = <T>(path: string, signal?: AbortSignal) =>
  request<T>(path, { method: 'DELETE', signal });

/* ------------------------------------------------------------------ */
/* Agents                                                              */
/* ------------------------------------------------------------------ */

export const agentsApi = {
  list: (signal?: AbortSignal) => get<AgentListResponse>('/agents', undefined, signal),

  getById: (agentId: string, signal?: AbortSignal) =>
    get<Agent>(`/agents/${encodeURIComponent(agentId)}`, undefined, signal),

  state: (agentId: string, signal?: AbortSignal) =>
    get<AgentState>(`/agents/${encodeURIComponent(agentId)}/state`, undefined, signal),

  sessions: (agentId: string, signal?: AbortSignal) =>
    get<SessionListResponse>(
      '/sessions',
      { agent_id: agentId },
      signal,
    ),

  create: (input: CreateAgentInput, signal?: AbortSignal) =>
    post<Agent>('/agents', input, signal),

  update: (agentId: string, input: Partial<CreateAgentInput>, signal?: AbortSignal) =>
    patch<Agent>(`/agents/${encodeURIComponent(agentId)}`, input, signal),

  remove: (agentId: string, signal?: AbortSignal) =>
    del<void>(`/agents/${encodeURIComponent(agentId)}`, signal),

  run: (agentId: string, input: RunAgentInput, signal?: AbortSignal) =>
    post<RunAgentResult>(`/agents/${encodeURIComponent(agentId)}/run`, input, signal),

  stop: (agentId: string, signal?: AbortSignal) =>
    post<AgentState>(`/agents/${encodeURIComponent(agentId)}/stop`, undefined, signal),
};

/* ------------------------------------------------------------------ */
/* Sessions                                                            */
/* ------------------------------------------------------------------ */

export const sessionsApi = {
  list: (signal?: AbortSignal) => get<SessionListResponse>('/sessions', undefined, signal),

  getById: (sessionId: string, signal?: AbortSignal) =>
    get<Session>(`/sessions/${encodeURIComponent(sessionId)}`, undefined, signal),

  close: (sessionId: string, signal?: AbortSignal) =>
    del<void>(`/sessions/${encodeURIComponent(sessionId)}`, signal),
};

/* ------------------------------------------------------------------ */
/* Workflows                                                           */
/* ------------------------------------------------------------------ */

export const workflowsApi = {
  list: (signal?: AbortSignal) => get<WorkflowListResponse>('/workflows', undefined, signal),

  getById: (workflowId: string, signal?: AbortSignal) =>
    get<Workflow>(`/workflows/${encodeURIComponent(workflowId)}`, undefined, signal),

  create: (input: CreateWorkflowInput, signal?: AbortSignal) =>
    post<Workflow>('/workflows', input, signal),

  remove: (workflowId: string, signal?: AbortSignal) =>
    del<void>(`/workflows/${encodeURIComponent(workflowId)}`, signal),

  run: (workflowId: string, input: RunWorkflowInput, signal?: AbortSignal) =>
    post<WorkflowExecution>(`/workflows/${encodeURIComponent(workflowId)}/run`, input, signal),

  cancel: (executionId: string, signal?: AbortSignal) =>
    post<WorkflowExecution>(
      `/workflows/executions/${encodeURIComponent(executionId)}/cancel`,
      undefined,
      signal,
    ),

  executions: (workflowId?: string, signal?: AbortSignal) =>
    get<ExecutionListResponse>(
      '/workflows/executions',
      workflowId ? { workflow_id: workflowId } : undefined,
      signal,
    ),

  execution: (executionId: string, signal?: AbortSignal) =>
    get<WorkflowExecution>(
      `/workflows/executions/${encodeURIComponent(executionId)}`,
      undefined,
      signal,
    ),

  steps: (executionId: string, signal?: AbortSignal) =>
    get<StepLogResponse>(
      `/workflows/executions/${encodeURIComponent(executionId)}/steps`,
      undefined,
      signal,
    ),
};

/* ------------------------------------------------------------------ */
/* Messages                                                            */
/* ------------------------------------------------------------------ */

export const messagesApi = {
  list: (
    params: { session_id?: string; agent_id?: string; limit?: number } = {},
    signal?: AbortSignal,
  ) => get<MessageListResponse>('/messages', params, signal),

  send: (input: SendMessageInput, signal?: AbortSignal) =>
    post<Message>('/messages', input, signal),

  thread: (sessionId: string, limit = 100, signal?: AbortSignal) =>
    get<MessageListResponse>(
      `/messages/thread/${encodeURIComponent(sessionId)}`,
      { limit },
      signal,
    ),

  broadcast: (input: Omit<SendMessageInput, 'receiver_id'>, signal?: AbortSignal) =>
    post<Message>('/messages/broadcast', input, signal),
};

/* ------------------------------------------------------------------ */
/* Tools                                                               */
/* ------------------------------------------------------------------ */

export const toolsApi = {
  list: (signal?: AbortSignal) => get<ToolListResponse>('/tools', undefined, signal),

  getByName: (name: string, signal?: AbortSignal) =>
    get<Tool>(`/tools/${encodeURIComponent(name)}`, undefined, signal),

  execute: (name: string, args: Record<string, unknown>, signal?: AbortSignal) =>
    post<ToolExecutionResult>(
      `/tools/${encodeURIComponent(name)}/execute`,
      { arguments: args },
      signal,
    ),
};

/* ------------------------------------------------------------------ */
/* Metrics / system                                                    */
/* ------------------------------------------------------------------ */

export const systemApi = {
  health: (signal?: AbortSignal) => get<HealthResponse>('/health', undefined, signal),
  providers: (signal?: AbortSignal) => get<ProviderListResponse>('/providers', undefined, signal),
};

export const metricsApi = {
  /**
   * The backend exposes counters across several endpoints; this aggregates
   * them into the single `Metrics` shape the dashboard consumes.
   */
  async summary(signal?: AbortSignal): Promise<Metrics> {
    const [agents, sessions, executions, providers, tools, health] = await Promise.all([
      agentsApi.list(signal).catch(() => ({ agents: [], total: 0 }) as AgentListResponse),
      sessionsApi.list(signal).catch(() => ({ sessions: [], total: 0 }) as SessionListResponse),
      workflowsApi
        .executions(undefined, signal)
        .catch(() => ({ executions: [], total: 0 }) as ExecutionListResponse),
      systemApi
        .providers(signal)
        .catch(() => ({ providers: [], total: 0 }) as ProviderListResponse),
      toolsApi.list(signal).catch(() => ({ tools: [], total: 0 }) as ToolListResponse),
      systemApi.health(signal).catch(() => ({ status: 'unknown' }) as HealthResponse),
    ]);

    return {
      agents: agents.total ?? agents.agents.length,
      sessions: sessions.total ?? sessions.sessions.length,
      workflows: executions.total ?? executions.executions.length,
      messages: health.message_bus ?? 0,
      providers: providers.total ?? providers.providers.length,
      tools: tools.total ?? tools.tools.length,
      healthy: health.status === 'healthy',
      status: health.status,
      updated_at: new Date().toISOString(),
    };
  },
};

/* ------------------------------------------------------------------ */
/* Aggregate export                                                    */
/* ------------------------------------------------------------------ */

export const api = {
  request,
  agents: agentsApi,
  sessions: sessionsApi,
  workflows: workflowsApi,
  messages: messagesApi,
  tools: toolsApi,
  system: systemApi,
  metrics: metricsApi,
};

export type { WorkflowStepLog };

export default api;
