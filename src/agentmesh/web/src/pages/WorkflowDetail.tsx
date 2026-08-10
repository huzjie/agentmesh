import { useMemo, useState } from 'react';
import { Link, useNavigate, useParams } from 'react-router-dom';
import {
  AlertCircle,
  ArrowLeft,
  CheckCircle2,
  GitBranch,
  ListOrdered,
  Play,
  RefreshCw,
  Square,
  Timer,
} from 'lucide-react';
import CodeBlock from '../components/CodeBlock';
import EmptyState from '../components/EmptyState';
import Loading from '../components/Loading';
import MetricsCard from '../components/MetricsCard';
import Modal from '../components/Modal';
import StatusBadge from '../components/StatusBadge';
import Tooltip from '../components/Tooltip';
import WorkflowGraph from '../components/WorkflowGraph';
import { useToast } from '../components/Toast';
import { useExecutionStatus, useWorkflow } from '../hooks/useWorkflows';
import {
  formatDateTime,
  formatDuration,
  formatElapsed,
  formatJSON,
  formatPercent,
  toBadgeStatus,
  truncateId,
} from '../utils/format';
import { WORKFLOW_STATUS_COLORS, routeTo } from '../utils/constants';
import type { GraphEdge, GraphNode, WorkflowExecution } from '../utils/types';

export default function WorkflowDetail() {
  const { workflowId } = useParams<{ workflowId: string }>();
  const navigate = useNavigate();
  const toast = useToast();

  const { workflow, executions, latestExecution, isLoading, error, refetch, run } =
    useWorkflow(workflowId);

  const [selectedExecutionId, setSelectedExecutionId] = useState<string | null>(null);
  const [runOpen, setRunOpen] = useState(false);
  const [input, setInput] = useState('');

  const executionId = selectedExecutionId ?? latestExecution?.execution_id;
  const { execution, steps, isActive, progress, cancel } = useExecutionStatus(executionId);

  const current: WorkflowExecution | undefined = execution ?? latestExecution;

  /* Build the graph from the workflow definition, colouring nodes with the
     live per-agent state coming from the current execution. */
  const { nodes, edges } = useMemo<{ nodes: GraphNode[]; edges: GraphEdge[] }>(() => {
    if (!workflow) return { nodes: [], edges: [] };

    const agents = workflow.agents ?? [];
    const agentStates = current?.agent_states ?? {};

    const graphNodes: GraphNode[] = [
      { id: '__start__', label: 'Start', type: 'start' },
      ...agents.map<GraphNode>(agent => ({
        id: agent.agent_id,
        label: agent.name,
        type: 'agent',
        status: toBadgeStatus(agentStates[agent.agent_id]?.status ?? agent.status),
      })),
      { id: '__end__', label: 'End', type: 'end' },
    ];

    const definedEdges = workflow.edges ?? [];
    const graphEdges: GraphEdge[] =
      definedEdges.length > 0
        ? definedEdges.map((edge, index) => ({
            id: `edge-${index}`,
            source: edge.source ?? edge.from ?? '__start__',
            target: edge.target ?? edge.to ?? '__end__',
            label: edge.label,
          }))
        : // Sequential fallback: start → a1 → a2 → ... → end
          agents.map<GraphEdge>((agent, index) => ({
            id: `edge-${index}`,
            source: index === 0 ? '__start__' : agents[index - 1].agent_id,
            target: agent.agent_id,
          }));

    if (definedEdges.length === 0 && agents.length > 0) {
      graphEdges.push({
        id: 'edge-end',
        source: agents[agents.length - 1].agent_id,
        target: '__end__',
      });
    }

    return { nodes: graphNodes, edges: graphEdges };
  }, [workflow, current]);

  async function handleRun() {
    if (!input.trim()) {
      toast.warning('Provide an input before starting the workflow.');
      return;
    }
    try {
      const started = await run.mutateAsync({ input: input.trim() });
      setSelectedExecutionId(started.execution_id);
      toast.success(`Execution ${truncateId(started.execution_id)} started.`, workflow?.name);
      setRunOpen(false);
      setInput('');
    } catch (runError) {
      toast.error((runError as Error).message, 'Failed to start workflow');
    }
  }

  async function handleCancel() {
    try {
      await cancel.mutateAsync();
      toast.info('Cancellation requested.');
    } catch (cancelError) {
      toast.error((cancelError as Error).message, 'Cancel failed');
    }
  }

  if (isLoading) return <Loading fullPage label="Loading workflow..." />;

  if (error || !workflow) {
    return (
      <div className="p-6">
        <button
          onClick={() => navigate('/workflows')}
          className="inline-flex items-center gap-2 text-sm text-gray-500 hover:text-gray-700 dark:hover:text-gray-300 mb-6"
        >
          <ArrowLeft className="w-4 h-4" /> Back to workflows
        </button>
        <EmptyState
          icon={AlertCircle}
          title="Workflow not found"
          description={error?.message ?? `No workflow matches the id "${workflowId}".`}
          action={{ label: 'Back to workflows', onClick: () => navigate('/workflows') }}
        />
      </div>
    );
  }

  const statusStyle = current ? WORKFLOW_STATUS_COLORS[current.status] : null;

  return (
    <div className="p-6 space-y-6">
      {/* Header */}
      <div className="flex items-start justify-between gap-4">
        <div className="min-w-0">
          <Link
            to="/workflows"
            className="inline-flex items-center gap-2 text-sm text-gray-500 hover:text-gray-700 dark:hover:text-gray-300"
          >
            <ArrowLeft className="w-4 h-4" /> Workflows
          </Link>

          <div className="flex items-center gap-3 mt-2">
            <div className="w-11 h-11 rounded-full bg-primary-50 dark:bg-primary-900/30 flex items-center justify-center">
              <GitBranch className="w-6 h-6 text-primary-600 dark:text-primary-400" />
            </div>
            <div className="min-w-0">
              <h2 className="text-2xl font-bold text-gray-900 dark:text-gray-100 truncate">
                {workflow.name}
              </h2>
              <p className="text-xs text-gray-500 font-mono">{workflow.workflow_id}</p>
            </div>
            <span className="inline-flex px-2.5 py-1 text-xs font-medium rounded-full bg-primary-50 text-primary-700 dark:bg-primary-900/30 dark:text-primary-400 capitalize">
              {workflow.topology}
            </span>
            {statusStyle && (
              <span
                className={`inline-flex items-center gap-1.5 px-2.5 py-1 text-xs font-medium rounded-full ${statusStyle.bg} ${statusStyle.text}`}
              >
                <span className={`w-2 h-2 rounded-full ${statusStyle.dot}`} />
                {statusStyle.label}
              </span>
            )}
          </div>

          {workflow.description && (
            <p className="mt-2 text-sm text-gray-500 dark:text-gray-400">{workflow.description}</p>
          )}
        </div>

        <div className="flex items-center gap-2">
          <Tooltip content="Refresh">
            <button
              onClick={refetch}
              className="p-2 rounded-lg text-gray-400 hover:text-gray-600 dark:hover:text-gray-300 hover:bg-gray-100 dark:hover:bg-gray-800 transition-colors"
            >
              <RefreshCw className="w-4 h-4" />
            </button>
          </Tooltip>

          <button
            onClick={handleCancel}
            disabled={!isActive || cancel.isPending}
            className="flex items-center gap-2 px-3 py-2 text-sm font-medium text-gray-700 dark:text-gray-300 bg-white dark:bg-gray-800 border border-gray-300 dark:border-gray-700 rounded-lg hover:bg-gray-50 dark:hover:bg-gray-700 transition-colors disabled:opacity-50"
          >
            <Square className="w-4 h-4" /> Cancel
          </button>

          <button
            onClick={() => setRunOpen(true)}
            className="flex items-center gap-2 px-4 py-2 text-sm font-medium bg-primary-600 text-white rounded-lg hover:bg-primary-700 transition-colors"
          >
            <Play className="w-4 h-4" /> Run workflow
          </button>
        </div>
      </div>

      {/* Execution summary */}
      <div className="grid grid-cols-2 lg:grid-cols-4 gap-4">
        <MetricsCard
          label="Progress"
          value={current ? `${current.current_step}/${current.total_steps}` : '—'}
          icon={ListOrdered}
          color="text-blue-500"
        />
        <MetricsCard
          label="Completion"
          value={formatPercent(progress, 0)}
          icon={CheckCircle2}
          color="text-green-500"
        />
        <MetricsCard
          label="Elapsed"
          value={formatElapsed(current?.started_at, current?.completed_at)}
          icon={Timer}
          color="text-purple-500"
        />
        <MetricsCard
          label="Errors"
          value={current?.errors?.length ?? 0}
          icon={AlertCircle}
          color="text-red-500"
        />
      </div>

      {/* Execution picker */}
      {executions.length > 0 && (
        <div className="flex items-center gap-3">
          <label className="text-sm font-medium text-gray-700 dark:text-gray-300">Execution</label>
          <select
            value={executionId ?? ''}
            onChange={event => setSelectedExecutionId(event.target.value)}
            className="px-3 py-1.5 text-sm border border-gray-300 dark:border-gray-700 rounded-lg bg-white dark:bg-gray-800 text-gray-900 dark:text-gray-100"
          >
            {executions.map(item => (
              <option key={item.execution_id} value={item.execution_id}>
                {truncateId(item.execution_id, 16)} — {item.status}
              </option>
            ))}
          </select>
          {isActive && <Loading size="sm" label="Live" />}
        </div>
      )}

      {/* Graph */}
      <WorkflowGraph nodes={nodes} edges={edges} />

      {/* Step logs */}
      <div className="bg-white dark:bg-gray-900 rounded-xl border border-gray-200 dark:border-gray-800 overflow-hidden">
        <div className="px-6 py-4 border-b border-gray-200 dark:border-gray-800 flex items-center justify-between">
          <h3 className="text-lg font-semibold text-gray-900 dark:text-gray-100 flex items-center gap-2">
            <ListOrdered className="w-5 h-5 text-primary-500" />
            Step logs
          </h3>
          {current && (
            <span className="text-xs text-gray-400 font-mono">
              {truncateId(current.execution_id, 20)}
            </span>
          )}
        </div>

        {steps.length === 0 ? (
          <EmptyState
            compact
            icon={ListOrdered}
            title="No step logs"
            description={
              current
                ? 'Steps will appear here as the workflow progresses.'
                : 'Run the workflow to produce step logs.'
            }
          />
        ) : (
          <ol className="divide-y divide-gray-100 dark:divide-gray-800">
            {steps.map(step => (
              <li key={`${step.step}-${step.agent_id}`} className="px-6 py-4">
                <div className="flex items-start gap-4">
                  <div className="flex-shrink-0 w-8 h-8 rounded-full bg-gray-100 dark:bg-gray-800 flex items-center justify-center text-xs font-semibold text-gray-600 dark:text-gray-300">
                    {step.step}
                  </div>

                  <div className="flex-1 min-w-0">
                    <div className="flex flex-wrap items-center gap-2">
                      <span className="text-sm font-medium text-gray-900 dark:text-gray-100">
                        {step.agent_name ?? step.agent_id}
                      </span>
                      <StatusBadge status={toBadgeStatus(step.status)} />
                      {step.duration_ms !== undefined && (
                        <span className="text-xs text-gray-400">
                          {formatDuration(step.duration_ms)}
                        </span>
                      )}
                      {step.started_at && (
                        <Tooltip content={formatDateTime(step.started_at)}>
                          <span className="text-xs text-gray-400">
                            {formatDateTime(step.started_at)}
                          </span>
                        </Tooltip>
                      )}
                    </div>

                    {step.output && (
                      <p className="mt-2 text-sm text-gray-700 dark:text-gray-300 whitespace-pre-wrap break-words">
                        {step.output}
                      </p>
                    )}

                    {step.error && (
                      <p className="mt-2 text-sm text-red-600 dark:text-red-400 break-words">
                        {step.error}
                      </p>
                    )}
                  </div>
                </div>
              </li>
            ))}
          </ol>
        )}
      </div>

      {/* Errors */}
      {current?.errors && current.errors.length > 0 && (
        <div className="bg-red-50 dark:bg-red-900/20 border border-red-200 dark:border-red-900/50 rounded-xl p-5">
          <h3 className="text-sm font-semibold text-red-700 dark:text-red-400 flex items-center gap-2">
            <AlertCircle className="w-4 h-4" />
            Execution errors
          </h3>
          <ul className="mt-3 space-y-1.5">
            {current.errors.map((message, index) => (
              <li key={index} className="text-sm text-red-600 dark:text-red-400 font-mono">
                {message}
              </li>
            ))}
          </ul>
        </div>
      )}

      {/* Results */}
      {current?.results && Object.keys(current.results).length > 0 && (
        <div className="space-y-3">
          <h3 className="text-lg font-semibold text-gray-900 dark:text-gray-100">Results</h3>
          <CodeBlock
            code={formatJSON(current.results)}
            language="json"
            title="results.json"
            showLineNumbers
          />
        </div>
      )}

      {/* Participating agents */}
      {workflow.agents && workflow.agents.length > 0 && (
        <div className="space-y-3">
          <h3 className="text-lg font-semibold text-gray-900 dark:text-gray-100">Agents</h3>
          <div className="grid grid-cols-1 md:grid-cols-2 lg:grid-cols-3 gap-4">
            {workflow.agents.map(agent => (
              <Link
                key={agent.agent_id}
                to={routeTo.agentDetail(agent.agent_id)}
                className="bg-white dark:bg-gray-900 rounded-xl p-4 border border-gray-200 dark:border-gray-800 hover:shadow-md transition-shadow"
              >
                <div className="flex items-center justify-between">
                  <span className="text-sm font-semibold text-gray-900 dark:text-gray-100">
                    {agent.name}
                  </span>
                  <StatusBadge
                    status={toBadgeStatus(
                      current?.agent_states?.[agent.agent_id]?.status ?? agent.status,
                    )}
                  />
                </div>
                <p className="mt-1 text-xs text-gray-500 font-mono">
                  {truncateId(agent.agent_id, 16)}
                </p>
                <p className="mt-2 text-xs text-gray-400 capitalize">
                  {agent.role} · {agent.provider ?? 'n/a'}
                </p>
              </Link>
            ))}
          </div>
        </div>
      )}

      {/* Run modal */}
      <Modal
        open={runOpen}
        onClose={() => setRunOpen(false)}
        title="Run workflow"
        description={`Start a new execution of ${workflow.name}.`}
        size="lg"
        footer={
          <>
            <button
              onClick={() => setRunOpen(false)}
              className="px-4 py-2 text-sm font-medium text-gray-700 dark:text-gray-300 bg-white dark:bg-gray-800 border border-gray-300 dark:border-gray-700 rounded-lg hover:bg-gray-50 dark:hover:bg-gray-700 transition-colors"
            >
              Cancel
            </button>
            <button
              onClick={handleRun}
              disabled={run.isPending}
              className="flex items-center gap-2 px-4 py-2 text-sm font-medium text-white bg-primary-600 rounded-lg hover:bg-primary-700 transition-colors disabled:opacity-50"
            >
              {run.isPending ? <Loading size="sm" label="" /> : <Play className="w-4 h-4" />}
              {run.isPending ? 'Starting...' : 'Start'}
            </button>
          </>
        }
      >
        <label className="block text-sm font-medium text-gray-700 dark:text-gray-300 mb-1.5">
          Workflow input
        </label>
        <textarea
          value={input}
          onChange={event => setInput(event.target.value)}
          rows={6}
          placeholder="Describe the objective for this run..."
          className="w-full px-3 py-2 border border-gray-300 dark:border-gray-700 rounded-lg bg-white dark:bg-gray-800 text-gray-900 dark:text-gray-100 placeholder-gray-400 focus:border-primary-400 focus:ring-1 focus:ring-primary-400 outline-none resize-y"
        />
        <p className="mt-2 text-xs text-gray-400">
          Topology: <span className="capitalize">{workflow.topology}</span> ·{' '}
          {workflow.agents?.length ?? 0} agents
        </p>
      </Modal>
    </div>
  );
}
