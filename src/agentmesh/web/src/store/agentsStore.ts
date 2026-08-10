/**
 * Client-side agent state.
 *
 * React Query owns the server cache; this store owns the *UI* state that
 * outlives a single component (selection, filters) plus a normalised mirror
 * of the agent list that WebSocket events can patch in real time.
 */

import { create } from 'zustand';
import type { Agent, AgentRole, AgentState, AgentStatus } from '../utils/types';

export interface AgentsFilters {
  search: string;
  role: AgentRole | 'all';
  status: AgentStatus | 'all';
}

interface AgentsStore {
  /** Normalised agents keyed by `agent_id`. */
  byId: Record<string, Agent>;
  /** Insertion order, kept so the table order is stable. */
  order: string[];
  /** Latest runtime state per agent, pushed by the WebSocket. */
  states: Record<string, AgentState>;
  selectedId: string | null;
  filters: AgentsFilters;

  setAgents: (agents: Agent[]) => void;
  upsertAgent: (agent: Agent) => void;
  removeAgent: (agentId: string) => void;
  setAgentStatus: (agentId: string, status: AgentStatus) => void;
  setAgentState: (state: AgentState) => void;
  select: (agentId: string | null) => void;
  setFilters: (patch: Partial<AgentsFilters>) => void;
  resetFilters: () => void;
  reset: () => void;
}

const initialFilters: AgentsFilters = { search: '', role: 'all', status: 'all' };

export const useAgentsStore = create<AgentsStore>((set) => ({
  byId: {},
  order: [],
  states: {},
  selectedId: null,
  filters: initialFilters,

  setAgents: agents =>
    set(() => ({
      byId: Object.fromEntries(agents.map(agent => [agent.agent_id, agent])),
      order: agents.map(agent => agent.agent_id),
    })),

  upsertAgent: agent =>
    set(state => ({
      byId: { ...state.byId, [agent.agent_id]: { ...state.byId[agent.agent_id], ...agent } },
      order: state.order.includes(agent.agent_id)
        ? state.order
        : [...state.order, agent.agent_id],
    })),

  removeAgent: agentId =>
    set(state => {
      const byId = { ...state.byId };
      const states = { ...state.states };
      delete byId[agentId];
      delete states[agentId];
      return {
        byId,
        states,
        order: state.order.filter(id => id !== agentId),
        selectedId: state.selectedId === agentId ? null : state.selectedId,
      };
    }),

  setAgentStatus: (agentId, status) =>
    set(state => {
      const agent = state.byId[agentId];
      if (!agent) return state;
      return { byId: { ...state.byId, [agentId]: { ...agent, status } } };
    }),

  setAgentState: agentState =>
    set(state => ({
      states: { ...state.states, [agentState.agent_id]: agentState },
      byId: state.byId[agentState.agent_id]
        ? {
            ...state.byId,
            [agentState.agent_id]: {
              ...state.byId[agentState.agent_id],
              status: agentState.status,
            },
          }
        : state.byId,
    })),

  select: agentId => set({ selectedId: agentId }),

  setFilters: patch => set(state => ({ filters: { ...state.filters, ...patch } })),

  resetFilters: () => set({ filters: initialFilters }),

  reset: () => set({ byId: {}, order: [], states: {}, selectedId: null, filters: initialFilters }),
}));

/* ------------------------------------------------------------------ */
/* Selectors                                                           */
/* ------------------------------------------------------------------ */

/**
 * These helpers allocate a new array on every call, so they must NOT be
 * passed directly to `useAgentsStore(...)` — `useSyncExternalStore` requires
 * a cached snapshot. Use them via `useAgentsStore.getState()` or wrap the
 * result in `useMemo` keyed on `byId` / `order`.
 */
export function selectAgentList(state: AgentsStore): Agent[] {
  return state.order.map(id => state.byId[id]).filter(Boolean);
}

export function filterAgents(agents: Agent[], filters: AgentsFilters): Agent[] {
  const { search, role, status } = filters;
  const needle = search.trim().toLowerCase();
  if (role === 'all' && status === 'all' && !needle) return agents;

  return agents.filter(agent => {
    if (role !== 'all' && agent.role !== role) return false;
    if (status !== 'all' && (agent.status ?? 'idle') !== status) return false;
    if (!needle) return true;
    return (
      agent.name.toLowerCase().includes(needle) ||
      agent.agent_id.toLowerCase().includes(needle) ||
      (agent.model ?? '').toLowerCase().includes(needle) ||
      (agent.provider ?? '').toLowerCase().includes(needle)
    );
  });
}

export function selectFilteredAgents(state: AgentsStore): Agent[] {
  return filterAgents(selectAgentList(state), state.filters);
}

export function selectSelectedAgent(state: AgentsStore): Agent | null {
  return state.selectedId ? (state.byId[state.selectedId] ?? null) : null;
}

export default useAgentsStore;
