/**
 * Client-side workflow + execution state.
 *
 * Holds the workflow definitions, the executions currently being watched and
 * the per-execution step logs streamed over the WebSocket.
 */

import { create } from 'zustand';
import type {
  Topology,
  Workflow,
  WorkflowExecution,
  WorkflowStatus,
  WorkflowStepLog,
} from '../utils/types';

export interface WorkflowsFilters {
  search: string;
  topology: Topology | 'all';
  status: WorkflowStatus | 'all';
}

interface WorkflowsStore {
  workflowsById: Record<string, Workflow>;
  workflowOrder: string[];

  executionsById: Record<string, WorkflowExecution>;
  executionOrder: string[];

  /** Step logs keyed by `execution_id`. */
  stepsByExecution: Record<string, WorkflowStepLog[]>;

  selectedWorkflowId: string | null;
  selectedExecutionId: string | null;
  filters: WorkflowsFilters;

  setWorkflows: (workflows: Workflow[]) => void;
  upsertWorkflow: (workflow: Workflow) => void;
  removeWorkflow: (workflowId: string) => void;

  setExecutions: (executions: WorkflowExecution[]) => void;
  upsertExecution: (execution: WorkflowExecution) => void;
  setExecutionStatus: (executionId: string, status: WorkflowStatus) => void;

  setSteps: (executionId: string, steps: WorkflowStepLog[]) => void;
  appendStep: (executionId: string, step: WorkflowStepLog) => void;

  selectWorkflow: (workflowId: string | null) => void;
  selectExecution: (executionId: string | null) => void;
  setFilters: (patch: Partial<WorkflowsFilters>) => void;
  reset: () => void;
}

const initialFilters: WorkflowsFilters = { search: '', topology: 'all', status: 'all' };

export const useWorkflowsStore = create<WorkflowsStore>((set) => ({
  workflowsById: {},
  workflowOrder: [],
  executionsById: {},
  executionOrder: [],
  stepsByExecution: {},
  selectedWorkflowId: null,
  selectedExecutionId: null,
  filters: initialFilters,

  setWorkflows: workflows =>
    set(() => ({
      workflowsById: Object.fromEntries(workflows.map(wf => [wf.workflow_id, wf])),
      workflowOrder: workflows.map(wf => wf.workflow_id),
    })),

  upsertWorkflow: workflow =>
    set(state => ({
      workflowsById: {
        ...state.workflowsById,
        [workflow.workflow_id]: { ...state.workflowsById[workflow.workflow_id], ...workflow },
      },
      workflowOrder: state.workflowOrder.includes(workflow.workflow_id)
        ? state.workflowOrder
        : [...state.workflowOrder, workflow.workflow_id],
    })),

  removeWorkflow: workflowId =>
    set(state => {
      const workflowsById = { ...state.workflowsById };
      delete workflowsById[workflowId];
      return {
        workflowsById,
        workflowOrder: state.workflowOrder.filter(id => id !== workflowId),
        selectedWorkflowId:
          state.selectedWorkflowId === workflowId ? null : state.selectedWorkflowId,
      };
    }),

  setExecutions: executions =>
    set(() => ({
      executionsById: Object.fromEntries(executions.map(exec => [exec.execution_id, exec])),
      executionOrder: executions.map(exec => exec.execution_id),
    })),

  upsertExecution: execution =>
    set(state => ({
      executionsById: {
        ...state.executionsById,
        [execution.execution_id]: {
          ...state.executionsById[execution.execution_id],
          ...execution,
        },
      },
      executionOrder: state.executionOrder.includes(execution.execution_id)
        ? state.executionOrder
        : [execution.execution_id, ...state.executionOrder],
    })),

  setExecutionStatus: (executionId, status) =>
    set(state => {
      const execution = state.executionsById[executionId];
      if (!execution) return state;
      return {
        executionsById: {
          ...state.executionsById,
          [executionId]: { ...execution, status },
        },
      };
    }),

  setSteps: (executionId, steps) =>
    set(state => ({
      stepsByExecution: { ...state.stepsByExecution, [executionId]: steps },
    })),

  appendStep: (executionId, step) =>
    set(state => {
      const existing = state.stepsByExecution[executionId] ?? [];
      const index = existing.findIndex(item => item.step === step.step);
      const next =
        index >= 0
          ? existing.map((item, i) => (i === index ? { ...item, ...step } : item))
          : [...existing, step];
      return { stepsByExecution: { ...state.stepsByExecution, [executionId]: next } };
    }),

  selectWorkflow: workflowId => set({ selectedWorkflowId: workflowId }),
  selectExecution: executionId => set({ selectedExecutionId: executionId }),
  setFilters: patch => set(state => ({ filters: { ...state.filters, ...patch } })),

  reset: () =>
    set({
      workflowsById: {},
      workflowOrder: [],
      executionsById: {},
      executionOrder: [],
      stepsByExecution: {},
      selectedWorkflowId: null,
      selectedExecutionId: null,
      filters: initialFilters,
    }),
}));

/* ------------------------------------------------------------------ */
/* Selectors                                                           */
/* ------------------------------------------------------------------ */

export function selectWorkflowList(state: WorkflowsStore): Workflow[] {
  return state.workflowOrder.map(id => state.workflowsById[id]).filter(Boolean);
}

export function selectExecutionList(state: WorkflowsStore): WorkflowExecution[] {
  return state.executionOrder.map(id => state.executionsById[id]).filter(Boolean);
}

export function selectFilteredWorkflows(state: WorkflowsStore): Workflow[] {
  const { search, topology } = state.filters;
  const needle = search.trim().toLowerCase();

  return selectWorkflowList(state).filter(workflow => {
    if (topology !== 'all' && workflow.topology !== topology) return false;
    if (!needle) return true;
    return (
      workflow.name.toLowerCase().includes(needle) ||
      workflow.workflow_id.toLowerCase().includes(needle)
    );
  });
}

export function selectExecutionsForWorkflow(
  state: WorkflowsStore,
  workflowId: string,
): WorkflowExecution[] {
  return selectExecutionList(state).filter(exec => exec.workflow_id === workflowId);
}

export default useWorkflowsStore;
