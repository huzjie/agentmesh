import { useMemo, useState } from 'react';
import { Link, useNavigate, useParams } from 'react-router-dom';
import {
  Activity,
  AlertCircle,
  ArrowLeft,
  Bot,
  Cpu,
  Hash,
  MessageSquare,
  Play,
  RefreshCw,
  Square,
  Wrench,
} from 'lucide-react';
import CodeBlock from '../components/CodeBlock';
import DataTable from '../components/DataTable';
import EmptyState from '../components/EmptyState';
import Loading from '../components/Loading';
import MessageLog from '../components/MessageLog';
import MetricsCard from '../components/MetricsCard';
import Modal from '../components/Modal';
import StatusBadge from '../components/StatusBadge';
import Tooltip from '../components/Tooltip';
import { useToast } from '../components/Toast';
import { useAgent } from '../hooks/useAgents';
import { useMessages } from '../hooks/useMessages';
import {
  formatDateTime,
  formatJSON,
  formatRelativeTime,
  toBadgeStatus,
  truncateId,
} from '../utils/format';
import { routeTo } from '../utils/constants';
import type { Column } from '../components/DataTable';
import type { Session } from '../utils/types';

export default function AgentDetail() {
  const { agentId } = useParams<{ agentId: string }>();
  const navigate = useNavigate();
  const toast = useToast();

  const { agent, state, sessions, isLoading, error, refetch, run, stop } = useAgent(agentId);

  const [activeSessionId, setActiveSessionId] = useState<string | null>(null);
  const [runOpen, setRunOpen] = useState(false);
  const [task, setTask] = useState('');

  const sessionId = activeSessionId ?? sessions[0]?.session_id;
  const { logMessages, isLoading: messagesLoading } = useMessages({
    sessionId,
    senderId: 'dashboard',
    receiverId: agentId,
  });

  const badgeStatus = toBadgeStatus(state?.status ?? agent?.status);

  const sessionColumns = useMemo<Column<Session>[]>(
    () => [
      {
        key: 'session_id',
        header: 'Session',
        render: session => (
          <span className="font-mono text-gray-500">{truncateId(session.session_id, 16)}</span>
        ),
      },
      {
        key: 'status',
        header: 'Status',
        render: session => <StatusBadge status={toBadgeStatus(session.status)} />,
      },
      {
        key: 'message_count',
        header: 'Messages',
        align: 'right',
        accessor: session => session.message_count,
      },
      {
        key: 'peers',
        header: 'Peers',
        accessor: session => session.peers.length,
        render: session => (
          <span className="text-gray-500">{session.peers.length || '—'}</span>
        ),
      },
      {
        key: 'last_active',
        header: 'Last active',
        accessor: session => new Date(session.last_active).getTime(),
        render: session => (
          <Tooltip content={formatDateTime(session.last_active)}>
            <span className="text-gray-500">{formatRelativeTime(session.last_active)}</span>
          </Tooltip>
        ),
      },
    ],
    [],
  );

  async function handleRun() {
    if (!task.trim()) {
      toast.warning('Enter a task before running the agent.');
      return;
    }
    try {
      const result = await run.mutateAsync({ task: task.trim(), session_id: sessionId });
      toast.success(`Run finished with status "${result.status}".`, agent?.name);
      setRunOpen(false);
      setTask('');
      refetch();
    } catch (runError) {
      toast.error((runError as Error).message, 'Run failed');
    }
  }

  async function handleStop() {
    try {
      await stop.mutateAsync();
      toast.info('Stop signal sent.', agent?.name);
    } catch (stopError) {
      toast.error((stopError as Error).message, 'Stop failed');
    }
  }

  if (isLoading) {
    return <Loading fullPage label="Loading agent..." />;
  }

  if (error || !agent) {
    return (
      <div className="p-6">
        <button
          onClick={() => navigate('/agents')}
          className="inline-flex items-center gap-2 text-sm text-gray-500 hover:text-gray-700 dark:hover:text-gray-300 mb-6"
        >
          <ArrowLeft className="w-4 h-4" /> Back to agents
        </button>
        <EmptyState
          icon={AlertCircle}
          title="Agent not found"
          description={error?.message ?? `No agent matches the id "${agentId}".`}
          action={{ label: 'Back to agents', onClick: () => navigate('/agents') }}
        />
      </div>
    );
  }

  return (
    <div className="p-6 space-y-6">
      {/* Header */}
      <div className="flex items-start justify-between gap-4">
        <div className="min-w-0">
          <Link
            to="/agents"
            className="inline-flex items-center gap-2 text-sm text-gray-500 hover:text-gray-700 dark:hover:text-gray-300"
          >
            <ArrowLeft className="w-4 h-4" /> Agents
          </Link>

          <div className="flex items-center gap-3 mt-2">
            <div className="w-11 h-11 rounded-full bg-primary-50 dark:bg-primary-900/30 flex items-center justify-center">
              <Bot className="w-6 h-6 text-primary-600 dark:text-primary-400" />
            </div>
            <div className="min-w-0">
              <h2 className="text-2xl font-bold text-gray-900 dark:text-gray-100 truncate">
                {agent.name}
              </h2>
              <p className="text-xs text-gray-500 font-mono">{agent.agent_id}</p>
            </div>
            <StatusBadge status={badgeStatus} />
          </div>
        </div>

        <div className="flex items-center gap-2">
          <Tooltip content="Refresh agent data">
            <button
              onClick={refetch}
              className="p-2 rounded-lg text-gray-400 hover:text-gray-600 dark:hover:text-gray-300 hover:bg-gray-100 dark:hover:bg-gray-800 transition-colors"
            >
              <RefreshCw className="w-4 h-4" />
            </button>
          </Tooltip>

          <button
            onClick={handleStop}
            disabled={stop.isPending || badgeStatus !== 'running'}
            className="flex items-center gap-2 px-3 py-2 text-sm font-medium text-gray-700 dark:text-gray-300 bg-white dark:bg-gray-800 border border-gray-300 dark:border-gray-700 rounded-lg hover:bg-gray-50 dark:hover:bg-gray-700 transition-colors disabled:opacity-50"
          >
            <Square className="w-4 h-4" /> Stop
          </button>

          <button
            onClick={() => setRunOpen(true)}
            className="flex items-center gap-2 px-4 py-2 text-sm font-medium bg-primary-600 text-white rounded-lg hover:bg-primary-700 transition-colors"
          >
            <Play className="w-4 h-4" /> Run task
          </button>
        </div>
      </div>

      {/* Runtime metrics */}
      <div className="grid grid-cols-2 lg:grid-cols-4 gap-4">
        <MetricsCard
          label="Tokens used"
          value={state?.tokens_used ?? 0}
          icon={Cpu}
          color="text-blue-500"
        />
        <MetricsCard
          label="Tool calls"
          value={state?.tool_calls_count ?? 0}
          icon={Wrench}
          color="text-purple-500"
        />
        <MetricsCard
          label="Errors"
          value={state?.errors_count ?? 0}
          icon={AlertCircle}
          color="text-red-500"
        />
        <MetricsCard
          label="Sessions"
          value={sessions.length}
          icon={Activity}
          color="text-green-500"
        />
      </div>

      {/* Configuration */}
      <div className="grid grid-cols-1 lg:grid-cols-3 gap-6">
        <div className="bg-white dark:bg-gray-900 rounded-xl p-6 border border-gray-200 dark:border-gray-800 lg:col-span-1">
          <h3 className="text-lg font-semibold text-gray-900 dark:text-gray-100 mb-4">
            Configuration
          </h3>
          <dl className="space-y-3 text-sm">
            {[
              ['Role', agent.role],
              ['Provider', agent.provider ?? '—'],
              ['Model', agent.model || '—'],
              ['Temperature', String(agent.temperature ?? '—')],
              ['Max tokens', String(agent.max_tokens ?? '—')],
              ['Sandbox', agent.sandbox_type ?? '—'],
              ['Memory', agent.memory_enabled === false ? 'Disabled' : 'Enabled'],
              ['Current task', state?.current_task ?? '—'],
              ['Last heartbeat', formatRelativeTime(state?.last_heartbeat)],
            ].map(([label, value]) => (
              <div key={label} className="flex items-center justify-between gap-4">
                <dt className="text-gray-500 dark:text-gray-400">{label}</dt>
                <dd className="font-medium text-gray-900 dark:text-gray-100 truncate">{value}</dd>
              </div>
            ))}
          </dl>

          {agent.tools && agent.tools.length > 0 && (
            <div className="mt-5 pt-5 border-t border-gray-100 dark:border-gray-800">
              <p className="text-xs font-medium text-gray-500 uppercase tracking-wide mb-2">
                Tools
              </p>
              <div className="flex flex-wrap gap-1.5">
                {agent.tools.map(tool => (
                  <Tooltip key={tool.name} content={tool.description}>
                    <span className="inline-flex px-2 py-1 text-xs font-medium rounded-full bg-gray-100 dark:bg-gray-800 text-gray-600 dark:text-gray-400">
                      {tool.name}
                    </span>
                  </Tooltip>
                ))}
              </div>
            </div>
          )}
        </div>

        {/* Messages */}
        <div className="lg:col-span-2 space-y-4">
          <div className="flex items-center justify-between">
            <h3 className="text-lg font-semibold text-gray-900 dark:text-gray-100 flex items-center gap-2">
              <MessageSquare className="w-5 h-5 text-primary-500" />
              Conversation
              {sessionId && (
                <span className="text-xs font-normal text-gray-400 font-mono">
                  {truncateId(sessionId, 16)}
                </span>
              )}
            </h3>

            {sessions.length > 1 && (
              <select
                value={sessionId ?? ''}
                onChange={event => setActiveSessionId(event.target.value)}
                className="px-3 py-1.5 text-sm border border-gray-300 dark:border-gray-700 rounded-lg bg-white dark:bg-gray-800 text-gray-900 dark:text-gray-100"
              >
                {sessions.map(session => (
                  <option key={session.session_id} value={session.session_id}>
                    {truncateId(session.session_id, 16)}
                  </option>
                ))}
              </select>
            )}
          </div>

          <MessageLog
            messages={logMessages}
            loading={messagesLoading}
            maxHeight="380px"
            emptyText="No messages exchanged with this agent yet."
          />
        </div>
      </div>

      {/* Sessions */}
      <div className="space-y-3">
        <h3 className="text-lg font-semibold text-gray-900 dark:text-gray-100 flex items-center gap-2">
          <Hash className="w-5 h-5 text-primary-500" />
          Sessions
        </h3>
        <DataTable
          columns={sessionColumns}
          rows={sessions}
          rowKey={session => session.session_id}
          onRowClick={session => setActiveSessionId(session.session_id)}
          initialSortKey="last_active"
          initialSortDirection="desc"
          emptyTitle="No sessions"
          emptyDescription="This agent has not opened a session yet."
        />
      </div>

      {/* Raw config */}
      <div className="space-y-3">
        <h3 className="text-lg font-semibold text-gray-900 dark:text-gray-100">Raw definition</h3>
        <CodeBlock
          code={formatJSON(agent)}
          language="json"
          title={`${agent.name}.json`}
          showLineNumbers
          maxHeight="320px"
        />
      </div>

      {/* Run modal */}
      <Modal
        open={runOpen}
        onClose={() => setRunOpen(false)}
        title="Run a task"
        description={`Dispatch a task to ${agent.name}.`}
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
              {run.isPending ? 'Running...' : 'Run'}
            </button>
          </>
        }
      >
        <label className="block text-sm font-medium text-gray-700 dark:text-gray-300 mb-1.5">
          Task
        </label>
        <textarea
          value={task}
          onChange={event => setTask(event.target.value)}
          rows={6}
          placeholder="Summarise the latest deployment logs and flag anomalies..."
          className="w-full px-3 py-2 border border-gray-300 dark:border-gray-700 rounded-lg bg-white dark:bg-gray-800 text-gray-900 dark:text-gray-100 placeholder-gray-400 focus:border-primary-400 focus:ring-1 focus:ring-primary-400 outline-none resize-y"
        />
        <p className="mt-2 text-xs text-gray-400">
          The task runs in session {sessionId ? truncateId(sessionId, 16) : '(new session)'}.
        </p>
      </Modal>

      {/* Cross-link to the workflow view when the agent belongs to one */}
      {state?.metadata && typeof state.metadata.workflow_id === 'string' && (
        <Link
          to={routeTo.workflowDetail(state.metadata.workflow_id)}
          className="inline-flex items-center gap-2 text-sm text-primary-600 hover:text-primary-700"
        >
          View parent workflow
        </Link>
      )}
    </div>
  );
}
