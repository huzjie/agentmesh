/**
 * Agent data hooks — react-query for the server cache, zustand for UI state.
 */

import { useEffect } from 'react';
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query';
import type { UseMutationResult, UseQueryResult } from '@tanstack/react-query';
import { agentsApi } from '../services/api';
import { POLL_INTERVALS } from '../utils/constants';
import { useAgentsStore } from '../store/agentsStore';
import { useWebSocketEvent } from './useWebSocket';
import type {
  Agent,
  AgentState,
  CreateAgentInput,
  RunAgentInput,
  RunAgentResult,
  Session,
} from '../utils/types';

export const agentKeys = {
  all: ['agents'] as const,
  detail: (agentId: string) => ['agents', agentId] as const,
  state: (agentId: string) => ['agents', agentId, 'state'] as const,
  sessions: (agentId: string) => ['agents', agentId, 'sessions'] as const,
};

export interface UseAgentsResult {
  agents: Agent[];
  total: number;
  isLoading: boolean;
  isFetching: boolean;
  error: Error | null;
  refetch: () => void;
  create: UseMutationResult<Agent, Error, CreateAgentInput>;
  remove: UseMutationResult<void, Error, string>;
  run: UseMutationResult<RunAgentResult, Error, { agentId: string; input: RunAgentInput }>;
  stop: UseMutationResult<AgentState, Error, string>;
}

/**
 * List agents (polled), plus create/delete/run/stop mutations.
 * Keeps `agentsStore` in sync so other views can read the same list without
 * re-fetching, and applies live `agent.status` WebSocket patches.
 */
export function useAgents(): UseAgentsResult {
  const queryClient = useQueryClient();
  const setAgents = useAgentsStore(state => state.setAgents);
  const setAgentStatus = useAgentsStore(state => state.setAgentStatus);
  const removeFromStore = useAgentsStore(state => state.removeAgent);

  const query = useQuery({
    queryKey: agentKeys.all,
    queryFn: ({ signal }) => agentsApi.list(signal),
    refetchInterval: POLL_INTERVALS.agents,
  });

  const agents = query.data?.agents ?? [];

  useEffect(() => {
    if (query.data) setAgents(query.data.agents);
  }, [query.data, setAgents]);

  // Live status updates avoid waiting for the next poll.
  useWebSocketEvent<{ agent_id: string; status: Agent['status'] }>('agent.status', payload => {
    if (!payload?.agent_id || !payload.status) return;
    setAgentStatus(payload.agent_id, payload.status);
    queryClient.invalidateQueries({ queryKey: agentKeys.all });
  });

  const invalidate = () => queryClient.invalidateQueries({ queryKey: agentKeys.all });

  const create = useMutation<Agent, Error, CreateAgentInput>({
    mutationFn: input => agentsApi.create(input),
    onSuccess: agent => {
      useAgentsStore.getState().upsertAgent(agent);
      invalidate();
    },
  });

  const remove = useMutation<void, Error, string>({
    mutationFn: agentId => agentsApi.remove(agentId),
    onSuccess: (_data, agentId) => {
      removeFromStore(agentId);
      invalidate();
    },
  });

  const run = useMutation<RunAgentResult, Error, { agentId: string; input: RunAgentInput }>({
    mutationFn: ({ agentId, input }) => agentsApi.run(agentId, input),
    onSuccess: result => {
      queryClient.invalidateQueries({ queryKey: agentKeys.detail(result.agent_id) });
      invalidate();
    },
  });

  const stop = useMutation<AgentState, Error, string>({
    mutationFn: agentId => agentsApi.stop(agentId),
    onSuccess: state => {
      useAgentsStore.getState().setAgentState(state);
      invalidate();
    },
  });

  return {
    agents,
    total: query.data?.total ?? agents.length,
    isLoading: query.isLoading,
    isFetching: query.isFetching,
    error: query.error,
    refetch: () => void query.refetch(),
    create,
    remove,
    run,
    stop,
  };
}

export interface UseAgentResult {
  agent: Agent | undefined;
  state: AgentState | undefined;
  sessions: Session[];
  isLoading: boolean;
  error: Error | null;
  refetch: () => void;
  run: UseMutationResult<RunAgentResult, Error, RunAgentInput>;
  stop: UseMutationResult<AgentState, Error, void>;
}

/** Single-agent view: definition + runtime state + owned sessions. */
export function useAgent(agentId: string | undefined): UseAgentResult {
  const queryClient = useQueryClient();
  const enabled = Boolean(agentId);
  const id = agentId ?? '';

  const agentQuery: UseQueryResult<Agent, Error> = useQuery({
    queryKey: agentKeys.detail(id),
    queryFn: ({ signal }) => agentsApi.getById(id, signal),
    enabled,
  });

  const stateQuery = useQuery({
    queryKey: agentKeys.state(id),
    queryFn: ({ signal }) => agentsApi.state(id, signal),
    enabled,
    refetchInterval: POLL_INTERVALS.agents,
    // The endpoint is optional on older builds — don't spam retries.
    retry: false,
  });

  const sessionsQuery = useQuery({
    queryKey: agentKeys.sessions(id),
    queryFn: ({ signal }) => agentsApi.sessions(id, signal),
    enabled,
    refetchInterval: POLL_INTERVALS.agents,
  });

  useWebSocketEvent<AgentState>('agent.state', payload => {
    if (payload?.agent_id !== id) return;
    queryClient.setQueryData(agentKeys.state(id), payload);
    useAgentsStore.getState().setAgentState(payload);
  });

  const run = useMutation<RunAgentResult, Error, RunAgentInput>({
    mutationFn: input => agentsApi.run(id, input),
    onSuccess: () => {
      queryClient.invalidateQueries({ queryKey: agentKeys.state(id) });
      queryClient.invalidateQueries({ queryKey: agentKeys.sessions(id) });
    },
  });

  const stop = useMutation<AgentState, Error, void>({
    mutationFn: () => agentsApi.stop(id),
    onSuccess: state => {
      queryClient.setQueryData(agentKeys.state(id), state);
    },
  });

  return {
    agent: agentQuery.data,
    state: stateQuery.data,
    sessions: sessionsQuery.data?.sessions ?? [],
    isLoading: agentQuery.isLoading,
    error: agentQuery.error,
    refetch: () => {
      void agentQuery.refetch();
      void stateQuery.refetch();
      void sessionsQuery.refetch();
    },
    run,
    stop,
  };
}

export default useAgents;
