/**
 * AgentMesh TypeScript SDK — typed REST + WebSocket client.
 */
import axios, { AxiosInstance } from "axios";
import {
  Agent,
  CreateAgentOptions,
  CreateWorkflowOptions,
  Message,
  Metrics,
  RunResult,
  ToolInfo,
  Workflow,
} from "./types";

export class AgentMeshClient {
  private readonly http: AxiosInstance;
  private readonly baseUrl: string;
  private readonly apiKey: string;

  constructor(baseUrl: string, apiKey: string = "") {
    this.baseUrl = baseUrl.replace(/\/+$/, "");
    this.apiKey = apiKey;
    this.http = axios.create({
      baseURL: this.baseUrl,
      timeout: 60_000,
      headers: {
        "Content-Type": "application/json",
        Accept: "application/json",
        ...(apiKey ? { Authorization: `Bearer ${apiKey}` } : {}),
      },
    });
  }

  // ---------- Agents ----------

  async listAgents(): Promise<Agent[]> {
    const res = await this.http.get<{ agents: Agent[] }>("/api/v1/agents");
    return res.data.agents ?? res.data;
  }

  async createAgent(options: CreateAgentOptions): Promise<Agent> {
    const res = await this.http.post<Agent>("/api/v1/agents", options);
    return res.data;
  }

  async getAgent(id: string): Promise<Agent> {
    const res = await this.http.get<Agent>(`/api/v1/agents/${id}`);
    return res.data;
  }

  async runAgent(id: string, input?: string): Promise<RunResult> {
    const res = await this.http.post<RunResult>(`/api/v1/agents/${id}/run`, { input });
    return res.data;
  }

  async deleteAgent(id: string): Promise<void> {
    await this.http.delete(`/api/v1/agents/${id}`);
  }

  // ---------- Workflows ----------

  async listWorkflows(): Promise<Workflow[]> {
    const res = await this.http.get<{ workflows: Workflow[] }>("/api/v1/workflows");
    return res.data.workflows ?? res.data;
  }

  async createWorkflow(options: CreateWorkflowOptions): Promise<Workflow> {
    const res = await this.http.post<Workflow>("/api/v1/workflows", options);
    return res.data;
  }

  async runWorkflow(id: string, input?: string): Promise<RunResult> {
    const res = await this.http.post<RunResult>(`/api/v1/workflows/${id}/run`, { input });
    return res.data;
  }

  async getWorkflow(id: string): Promise<Workflow> {
    const res = await this.http.get<Workflow>(`/api/v1/workflows/${id}`);
    return res.data;
  }

  // ---------- Messages (cross-session) ----------

  async sendMessage(fromAgent: string, toAgent: string, content: string, topic?: string): Promise<Message> {
    const res = await this.http.post<Message>("/api/v1/messages", {
      from_agent: fromAgent,
      to_agent: toAgent,
      content,
      topic,
    });
    return res.data;
  }

  async listMessages(threadId?: string): Promise<Message[]> {
    const res = await this.http.get<{ messages: Message[] }>("/api/v1/messages", {
      params: threadId ? { thread: threadId } : {},
    });
    return res.data.messages ?? res.data;
  }

  // ---------- Tools ----------

  async listTools(): Promise<ToolInfo[]> {
    const res = await this.http.get<{ tools: ToolInfo[] }>("/api/v1/tools");
    return res.data.tools ?? res.data;
  }

  async executeTool(name: string, params: Record<string, unknown>): Promise<unknown> {
    const res = await this.http.post<{ result: unknown }>(`/api/v1/tools/${name}/execute`, params);
    return res.data.result ?? res.data;
  }

  // ---------- Metrics / Health ----------

  async getMetrics(): Promise<Metrics> {
    const res = await this.http.get<Metrics>("/api/v1/metrics", {
      headers: { Accept: "application/json" },
    });
    return res.data;
  }

  async health(): Promise<{ status: string }> {
    const res = await this.http.get<{ status: string }>("/health");
    return res.data;
  }

  // ---------- WebSocket ----------

  /**
   * Open a WebSocket connection to the live event stream.
   * Returns a WebSocket; messages arrive as JSON-encoded events
   * ({"type": "message", "data": {...}}).
   */
  connectSocket(path: string = "/ws"): WebSocket {
    const url = this.baseUrl.replace(/^http/, "ws") + path;
    const ws = new WebSocket(url);
    return ws;
  }
}
