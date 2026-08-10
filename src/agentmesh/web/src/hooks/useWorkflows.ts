/**
 * Workflow hooks: definitions, executions and status polling.
 */

import { useEffect } from 'react';
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query';
import type { UseMutationResult } from '@tanstack/react-query';
import { workflowsApi } from '../services/api';
import { POLL_INTERVALS } from '../utils/constants';
import { useWorkflowsStore } from '../store/workflowsStore';
import { useWebSocketEvent } from './useWebSocket';
import type {
  CreateWorkflowInput,
  RunWorkflowInput,
  Workflow,
  WorkflowExecution,
  WorkflowStepLog,
} from '../utils/types';

export const workflowKeys = {
  all: ['workflows'] as const,
  detail: (workflowId: string) => ['workflows', workflowId] as const,
  executions: (workflowId?: string) =>
    workflowId ? (['executions', workflowId] as const) : (['executions'] as const),
  execution: (executionId: string) => ['executions', 'detail', executionId] as const,
  steps: (executionId: string) => ['executions', 'detail', executionId, 'steps'] as const,
};

/** A workflow execution is "live" while it is pending or running. */
export function isActiveExecution(execution?: WorkflowExecution | null): boolean {
  return execution?.status === 'running' || execution?.status === 'pending';
}

export interface UseWorkflowsResult {
  workflows: Workflow[];
  executions: WorkflowExecution[];
  isLoading: boolean;
  isFetching: boolean;
  error: Error | null;
  refetch: () => void;
  create: UseMutationResult<Workflow, Error, CreateWorkflowInput>;
  remove: UseMutationResult<void, Error, string>;
  run: UseMutationResult<
    WorkflowExecution,
    Error,
    { workflowId: string; input: RunWorkflowInput }
  >;
  cancel: UseMutationResult<WorkflowExecution, Error, string>;
}

export function useWorkflows(): UseWorkflowsResult {
  const queryClient = useQueryClient();
  const setWorkflows = useWorkflowsStore(state => state.setWorkflows);
  const setExecutions = useWorkflowsStore(state => state.setExecutions);
  const upsertExecution = useWorkflowsStore(state => state.upsertExecution);

  const workflowsQuery = useQuery({
    queryKey: workflowKeys.all,
    queryFn: ({ signal }) => workflowsApi.list(signal),
    refetchInterval: POLL_INTERVALS.workflows,
    // Older backends only expose executions; treat a 404 as "no definitions".
    retry: false,
  });

  const executionsQuery = useQuery({
    queryKey: workflowKeys.executions(),
    queryFn: ({ signal }) => workflowsApi.executions(undefined, signal),
    refetchInterval: POLL_INTERVALS.workflows,
  });

  useEffect(() => {
    if (workflowsQuery.data) setWorkflows(workflowsQuery.data.workflows);
  }, [workflowsQuery.data, setWorkflows]);

  useEffect(() => {
    if (executionsQuery.data) setExecutions(executionsQuery.data.executions);
  }, [executionsQuery.data, setExecutions]);

  useWebSocketEvent<WorkflowExecution>('workflow.execution', payload => {
    if (!payload?.execution_id) return;
    upsertExecution(payload);
    queryClient.invalidateQueries({ queryKey: workflowKeys.executions() });
  });

  const invalidateAll = () => {
    queryClient.invalidateQueries({ queryKey: workflowKeys.all });
    queryClient.invalidateQueries({ queryKey: workflowKeys.executions() });
  };

  const create = useMutation<Workflow, Error, CreateWorkflowInput>({
    mutationFn: input => workflowsApi.create(input),
    onSuccess: workflow => {
      useWorkflowsStore.getState().upsertWorkflow(workflow);
      invalidateAll();
    },
  });

  const remove = useMutation<void, Error, string>({
    mutationFn: workflowId => workflowsApi.remove(workflowId),
    onSuccess: (_data, workflowId) => {
      useWorkflowsStore.getState().removeWorkflow(workflowId);
      invalidateAll();
    },
  });

  const run = useMutation<
    WorkflowExecution,
    Error,
    { workflowId: string; input: RunWorkflowInput }
  >({
    mutationFn: ({ workflowId, input }) => workflowsApi.run(workflowId, input),
    onSuccess: execution => {
      upsertExecution(execution);
      invalidateAll();
    },
  });

  const cancel = useMutation<WorkflowExecution, Error, string>({
    mutationFn: executionId => workflowsApi.cancel(executionId),
    onSuccess: execution => {
      upsertExecution(execution);
      invalidateAll();
    },
  });

  return {
    workflows: workflowsQuery.data?.workflows ?? [],
    executions: executionsQuery.data?.executions ?? [],
    isLoading: workflowsQuery.isLoading || executionsQuery.isLoading,
    isFetching: workflowsQuery.isFetching || executionsQuery.isFetching,
    error: workflowsQuery.error ?? executionsQuery.error,
    refetch: () => {
      void workflowsQuery.refetch();
      void executionsQuery.refetch();
    },
    create,
    remove,
    run,
    cancel,
  };
}

export interface UseWorkflowResult {
  workflow: Workflow | undefined;
  executions: WorkflowExecution[];
  latestExecution: WorkflowExecution | undefined;
  isLoading: boolean;
  error: Error | null;
  refetch: () => void;
  run: UseMutationResult<WorkflowExecution, Error, RunWorkflowInput>;
}

/** Single workflow: definition + its execution history. */
export function useWorkflow(workflowId: string | undefined): UseWorkflowResult {
  const queryClient = useQueryClient();
  const enabled = Boolean(workflowId);
  const id = workflowId ?? '';

  const workflowQuery = useQuery({
    queryKey: workflowKeys.detail(id),
    queryFn: ({ signal }) => workflowsApi.getById(id, signal),
    enabled,
  });

  const executionsQuery = useQuery({
    queryKey: workflowKeys.executions(id),
    queryFn: ({ signal }) => workflowsApi.executions(id, signal),
    enabled,
    refetchInterval: POLL_INTERVALS.workflows,
  });

  const executions = executionsQuery.data?.executions ?? [];

  const run = useMutation<WorkflowExecution, Error, RunWorkflowInput>({
    mutationFn: input => workflowsApi.run(id, input),
    onSuccess: execution => {
      useWorkflowsStore.getState().upsertExecution(execution);
      queryClient.invalidateQueries({ queryKey: workflowKeys.executions(id) });
    },
  });

  return {
    workflow: workflowQuery.data,
    executions,
    latestExecution: executions[0],
    isLoading: workflowQuery.isLoading,
    error: workflowQuery.error,
    refetch: () => {
      void workflowQuery.refetch();
      void executionsQuery.refetch();
    },
    run,
  };
}

export interface UseExecutionStatusResult {
  execution: WorkflowExecution | undefined;
  steps: WorkflowStepLog[];
  isLoading: boolean;
  isActive: boolean;
  progress: number;
  error: Error | null;
  cancel: UseMutationResult<WorkflowExecution, Error, void>;
}

/**
 * Poll a single execution until it reaches a terminal state, and merge in
 * `workflow.step` events streamed over the WebSocket.
 */
export function useExecutionStatus(executionId: string | undefined): UseExecutionStatusResult {
  const queryClient = useQueryClient();
  const enabled = Boolean(executionId);
  const id = executionId ?? '';

  const appendStep = useWorkflowsStore(state => state.appendStep);
  const setSteps = useWorkflowsStore(state => state.setSteps);
  const upsertExecution = useWorkflowsStore(state => state.upsertExecution);

  const executionQuery = useQuery({
    queryKey: workflowKeys.execution(id),
    queryFn: ({ signal }) => workflowsApi.execution(id, signal),
    enabled,
    // Stop polling once the run finished.
    refetchInterval: query =>
      isActiveExecution(query.state.data as WorkflowExecution | undefined)
        ? POLL_INTERVALS.execution
        : false,
  });

  const stepsQuery = useQuery({
    queryKey: workflowKeys.steps(id),
    queryFn: ({ signal }) => workflowsApi.steps(id, signal),
    enabled,
    retry: false,
    refetchInterval: isActiveExecution(executionQuery.data) ? POLL_INTERVALS.execution : false,
  });

  useEffect(() => {
    if (executionQuery.data) upsertExecution(executionQuery.data);
  }, [executionQuery.data, upsertExecution]);

  useEffect(() => {
    if (stepsQuery.data) setSteps(id, stepsQuery.data.steps);
  }, [stepsQuery.data, setSteps, id]);

  useWebSocketEvent<WorkflowStepLog & { execution_id?: string }>('workflow.step', payload => {
    if (!payload || (payload.execution_id && payload.execution_id !== id)) return;
    appendStep(id, payload);
    queryClient.invalidateQueries({ queryKey: workflowKeys.execution(id) });
  });

  const storedSteps = useWorkflowsStore(state => state.stepsByExecution[id]);
  const steps = storedSteps ?? stepsQuery.data?.steps ?? [];

  const execution = executionQuery.data;
  const progress =
    execution && execution.total_steps > 0
      ? Math.min(execution.current_step / execution.total_steps, 1)
      : 0;

  const cancel = useMutation<WorkflowExecution, Error, void>({
    mutationFn: () => workflowsApi.cancel(id),
    onSuccess: updated => {
      queryClient.setQueryData(workflowKeys.execution(id), updated);
      upsertExecution(updated);
    },
  });

  return {
    execution,
    steps,
    isLoading: executionQuery.isLoading,
    isActive: isActiveExecution(execution),
    progress,
    error: executionQuery.error,
    cancel,
  };
}

export default useWorkflows;
