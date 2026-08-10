import { useQuery } from '@tanstack/react-query';
import { Play, Square, Clock, CheckCircle, XCircle, GitBranch } from 'lucide-react';

const API_BASE = '/api/v1';
async function fetchJSON(url: string) {
  const res = await fetch(`${API_BASE}${url}`);
  return res.json();
}

const statusIcons: Record<string, any> = {
  running: { icon: Play, color: 'text-green-500', bg: 'bg-green-50' },
  completed: { icon: CheckCircle, color: 'text-blue-500', bg: 'bg-blue-50' },
  failed: { icon: XCircle, color: 'text-red-500', bg: 'bg-red-50' },
  cancelled: { icon: Square, color: 'text-gray-500', bg: 'bg-gray-50' },
  pending: { icon: Clock, color: 'text-yellow-500', bg: 'bg-yellow-50' },
};

export default function Workflows() {
  const { data, isLoading } = useQuery({ queryKey: ['executions'], queryFn: () => fetchJSON('/workflows/executions') });
  const executions = data?.executions || [];

  const topologies = ['sequential', 'parallel', 'dag', 'router', 'swarm'];

  return (
    <div className="p-6 space-y-6">
      <div>
        <h2 className="text-2xl font-bold text-gray-900 dark:text-gray-100">Workflows</h2>
        <p className="text-gray-500 mt-1">Multi-agent workflow orchestration</p>
      </div>

      {/* Topology Cards */}
      <div className="grid grid-cols-2 md:grid-cols-5 gap-4">
        {topologies.map(t => (
          <div key={t} className="bg-white dark:bg-gray-900 rounded-xl p-4 border border-gray-200 dark:border-gray-800 text-center">
            <GitBranch className="w-6 h-6 mx-auto text-primary-500 mb-2" />
            <p className="text-sm font-medium capitalize text-gray-900 dark:text-gray-100">{t}</p>
          </div>
        ))}
      </div>

      {/* Executions */}
      <div className="bg-white dark:bg-gray-900 rounded-xl border border-gray-200 dark:border-gray-800 overflow-hidden">
        <div className="px-6 py-4 border-b border-gray-200 dark:border-gray-800">
          <h3 className="text-lg font-semibold text-gray-900 dark:text-gray-100">Recent Executions</h3>
        </div>
        <table className="w-full">
          <thead>
            <tr className="border-b border-gray-200 dark:border-gray-800 bg-gray-50 dark:bg-gray-800/50">
              <th className="text-left px-6 py-3 text-sm font-medium text-gray-600 dark:text-gray-400">Execution ID</th>
              <th className="text-left px-6 py-3 text-sm font-medium text-gray-600 dark:text-gray-400">Workflow ID</th>
              <th className="text-left px-6 py-3 text-sm font-medium text-gray-600 dark:text-gray-400">Status</th>
              <th className="text-left px-6 py-3 text-sm font-medium text-gray-600 dark:text-gray-400">Started</th>
            </tr>
          </thead>
          <tbody>
            {executions.map((exec: any) => {
              const status = statusIcons[exec.status] || statusIcons.pending;
              const Icon = status.icon;
              return (
                <tr key={exec.execution_id} className="border-b border-gray-100 dark:border-gray-800 hover:bg-gray-50 dark:hover:bg-gray-800/30">
                  <td className="px-6 py-4 text-sm font-mono text-gray-500">{exec.execution_id?.slice(0, 12)}</td>
                  <td className="px-6 py-4 text-sm font-mono text-gray-500">{exec.workflow_id?.slice(0, 12)}</td>
                  <td className="px-6 py-4">
                    <span className={`inline-flex items-center gap-1.5 px-2 py-1 text-xs font-medium rounded-full ${status.bg} ${status.color}`}>
                      <Icon className="w-3 h-3" />
                      {exec.status}
                    </span>
                  </td>
                  <td className="px-6 py-4 text-sm text-gray-500">{exec.started_at ? new Date(exec.started_at).toLocaleString() : '-'}</td>
                </tr>
              );
            })}
            {executions.length === 0 && (
              <tr>
                <td colSpan={4} className="px-6 py-12 text-center text-gray-500">
                  No workflow executions yet
                </td>
              </tr>
            )}
          </tbody>
        </table>
      </div>
    </div>
  );
}
