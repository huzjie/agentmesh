import { useQuery } from '@tanstack/react-query';
import { MessageSquare, Send, ArrowRightLeft } from 'lucide-react';

const API_BASE = '/api/v1';
async function fetchJSON(url: string) {
  const res = await fetch(`${API_BASE}${url}`);
  return res.json();
}

export default function Messages() {
  const { data: sessions } = useQuery({ queryKey: ['sessions'], queryFn: () => fetchJSON('/sessions') });
  const peers = sessions?.sessions || [];

  return (
    <div className="p-6 space-y-6">
      <div>
        <h2 className="text-2xl font-bold text-gray-900 dark:text-gray-100">Messages</h2>
        <p className="text-gray-500 mt-1">Cross-session agent communication</p>
      </div>

      {/* Message Bus Status */}
      <div className="bg-white dark:bg-gray-900 rounded-xl p-6 border border-gray-200 dark:border-gray-800">
        <div className="flex items-center gap-3 mb-4">
          <MessageSquare className="w-5 h-5 text-primary-500" />
          <h3 className="text-lg font-semibold text-gray-900 dark:text-gray-100">Message Bus</h3>
        </div>
        <div className="grid grid-cols-3 gap-4">
          <div className="bg-gray-50 dark:bg-gray-800 rounded-lg p-4 text-center">
            <p className="text-2xl font-bold text-primary-600">{peers.length}</p>
            <p className="text-sm text-gray-500">Active Sessions</p>
          </div>
          <div className="bg-gray-50 dark:bg-gray-800 rounded-lg p-4 text-center">
            <p className="text-2xl font-bold text-green-600">0</p>
            <p className="text-sm text-gray-500">Messages Today</p>
          </div>
          <div className="bg-gray-50 dark:bg-gray-800 rounded-lg p-4 text-center">
            <p className="text-2xl font-bold text-purple-600">0</p>
            <p className="text-sm text-gray-500">Handoffs</p>
          </div>
        </div>
      </div>

      {/* Peer List */}
      <div className="bg-white dark:bg-gray-900 rounded-xl border border-gray-200 dark:border-gray-800 overflow-hidden">
        <div className="px-6 py-4 border-b border-gray-200 dark:border-gray-800">
          <div className="flex items-center gap-2">
            <ArrowRightLeft className="w-5 h-5 text-primary-500" />
            <h3 className="text-lg font-semibold text-gray-900 dark:text-gray-100">Peer Agents (ListAgents)</h3>
          </div>
        </div>
        <table className="w-full">
          <thead>
            <tr className="border-b border-gray-200 dark:border-gray-800 bg-gray-50 dark:bg-gray-800/50">
              <th className="text-left px-6 py-3 text-sm font-medium text-gray-600 dark:text-gray-400">Session ID</th>
              <th className="text-left px-6 py-3 text-sm font-medium text-gray-600 dark:text-gray-400">Agent ID</th>
              <th className="text-left px-6 py-3 text-sm font-medium text-gray-600 dark:text-gray-400">Status</th>
              <th className="text-left px-6 py-3 text-sm font-medium text-gray-600 dark:text-gray-400">Last Active</th>
              <th className="text-right px-6 py-3 text-sm font-medium text-gray-600 dark:text-gray-400">Action</th>
            </tr>
          </thead>
          <tbody>
            {peers.map((session: any) => (
              <tr key={session.session_id} className="border-b border-gray-100 dark:border-gray-800 hover:bg-gray-50 dark:hover:bg-gray-800/30">
                <td className="px-6 py-4 text-sm font-mono text-gray-500">{session.session_id?.slice(0, 16)}</td>
                <td className="px-6 py-4 text-sm font-mono text-gray-500">{session.agent_id?.slice(0, 12)}</td>
                <td className="px-6 py-4">
                  <span className="flex items-center gap-1.5 text-sm">
                    <span className={`w-2 h-2 rounded-full ${session.status === 'idle' ? 'bg-gray-400' : session.status === 'running' ? 'bg-green-500 animate-pulse' : 'bg-yellow-500'}`} />
                    {session.status}
                  </span>
                </td>
                <td className="px-6 py-4 text-sm text-gray-500">
                  {session.last_active ? new Date(session.last_active).toLocaleString() : '-'}
                </td>
                <td className="px-6 py-4 text-right">
                  <button className="inline-flex items-center gap-1 px-3 py-1 text-xs font-medium text-primary-600 bg-primary-50 rounded-lg hover:bg-primary-100">
                    <Send className="w-3 h-3" /> Message
                  </button>
                </td>
              </tr>
            ))}
            {peers.length === 0 && (
              <tr>
                <td colSpan={5} className="px-6 py-12 text-center text-gray-500">
                  No active peer sessions
                </td>
              </tr>
            )}
          </tbody>
        </table>
      </div>
    </div>
  );
}
