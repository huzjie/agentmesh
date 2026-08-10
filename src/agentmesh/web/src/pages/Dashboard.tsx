import { useQuery } from '@tanstack/react-query';
import { Users, GitBranch, MessageSquare, Activity, TrendingUp, Zap } from 'lucide-react';
import {
  LineChart, Line, XAxis, YAxis, CartesianGrid, Tooltip,
  ResponsiveContainer, BarChart, Bar,
} from 'recharts';

const API_BASE = '/api/v1';

async function fetchJSON(url: string) {
  const res = await fetch(`${API_BASE}${url}`);
  return res.json();
}

export default function Dashboard() {
  const { data: agents } = useQuery({ queryKey: ['agents'], queryFn: () => fetchJSON('/agents') });
  const { data: sessions } = useQuery({ queryKey: ['sessions'], queryFn: () => fetchJSON('/sessions') });
  const { data: executions } = useQuery({ queryKey: ['executions'], queryFn: () => fetchJSON('/workflows/executions') });
  const { data: providers } = useQuery({ queryKey: ['providers'], queryFn: () => fetchJSON('/providers') });
  const { data: health } = useQuery({ queryKey: ['health'], queryFn: () => fetchJSON('/health'), refetchInterval: 3000 });

  const stats = [
    { label: 'Agents', value: agents?.total || 0, icon: Users, color: 'text-blue-500', bg: 'bg-blue-50' },
    { label: 'Active Sessions', value: sessions?.total || 0, icon: Activity, color: 'text-green-500', bg: 'bg-green-50' },
    { label: 'Workflows', value: executions?.total || 0, icon: GitBranch, color: 'text-purple-500', bg: 'bg-purple-50' },
    { label: 'Messages', value: health?.message_bus || 0, icon: MessageSquare, color: 'text-orange-500', bg: 'bg-orange-50' },
    { label: 'Providers', value: providers?.total || 0, icon: Zap, color: 'text-cyan-500', bg: 'bg-cyan-50' },
    { label: 'Uptime', value: health?.status === 'healthy' ? 'OK' : 'DOWN', icon: TrendingUp, color: 'text-emerald-500', bg: 'bg-emerald-50' },
  ];

  const chartData = [
    { time: '00:00', agents: 2, messages: 45, workflows: 1 },
    { time: '04:00', agents: 3, messages: 32, workflows: 0 },
    { time: '08:00', agents: 5, messages: 128, workflows: 3 },
    { time: '12:00', agents: 8, messages: 256, workflows: 5 },
    { time: '16:00', agents: 6, messages: 189, workflows: 4 },
    { time: '20:00', agents: 4, messages: 98, workflows: 2 },
  ];

  return (
    <div className="p-6 space-y-6">
      <div>
        <h2 className="text-2xl font-bold text-gray-900 dark:text-gray-100">Dashboard</h2>
        <p className="text-gray-500 mt-1">Multi-Agent System Overview</p>
      </div>

      {/* Stats Grid */}
      <div className="grid grid-cols-2 md:grid-cols-3 lg:grid-cols-6 gap-4">
        {stats.map(({ label, value, icon: Icon, color, bg }) => (
          <div key={label} className={`${bg} dark:bg-opacity-10 rounded-xl p-4 border border-gray-200 dark:border-gray-800`}>
            <div className="flex items-center justify-between">
              <span className="text-sm text-gray-600 dark:text-gray-400">{label}</span>
              <Icon className={`w-5 h-5 ${color}`} />
            </div>
            <p className="text-2xl font-bold mt-2 text-gray-900 dark:text-gray-100">{value}</p>
          </div>
        ))}
      </div>

      {/* Charts */}
      <div className="grid grid-cols-1 lg:grid-cols-2 gap-6">
        <div className="bg-white dark:bg-gray-900 rounded-xl p-6 border border-gray-200 dark:border-gray-800">
          <h3 className="text-lg font-semibold mb-4 text-gray-900 dark:text-gray-100">Agent Activity</h3>
          <ResponsiveContainer width="100%" height={250}>
            <LineChart data={chartData}>
              <CartesianGrid strokeDasharray="3 3" stroke="#e5e7eb" />
              <XAxis dataKey="time" stroke="#9ca3af" fontSize={12} />
              <YAxis stroke="#9ca3af" fontSize={12} />
              <Tooltip />
              <Line type="monotone" dataKey="agents" stroke="#3b82f6" strokeWidth={2} dot={false} />
              <Line type="monotone" dataKey="workflows" stroke="#8b5cf6" strokeWidth={2} dot={false} />
            </LineChart>
          </ResponsiveContainer>
        </div>

        <div className="bg-white dark:bg-gray-900 rounded-xl p-6 border border-gray-200 dark:border-gray-800">
          <h3 className="text-lg font-semibold mb-4 text-gray-900 dark:text-gray-100">Message Throughput</h3>
          <ResponsiveContainer width="100%" height={250}>
            <BarChart data={chartData}>
              <CartesianGrid strokeDasharray="3 3" stroke="#e5e7eb" />
              <XAxis dataKey="time" stroke="#9ca3af" fontSize={12} />
              <YAxis stroke="#9ca3af" fontSize={12} />
              <Tooltip />
              <Bar dataKey="messages" fill="#f59e0b" radius={[4, 4, 0, 0]} />
            </BarChart>
          </ResponsiveContainer>
        </div>
      </div>

      {/* Recent Activity */}
      <div className="bg-white dark:bg-gray-900 rounded-xl p-6 border border-gray-200 dark:border-gray-800">
        <h3 className="text-lg font-semibold mb-4 text-gray-900 dark:text-gray-100">System Status</h3>
        <div className="space-y-3">
          <div className="flex items-center justify-between py-2 border-b border-gray-100 dark:border-gray-800">
            <span className="text-sm text-gray-600 dark:text-gray-400">API Server</span>
            <span className="flex items-center gap-2 text-sm">
              <span className="w-2 h-2 rounded-full bg-green-500" />
              Running on :8000
            </span>
          </div>
          <div className="flex items-center justify-between py-2 border-b border-gray-100 dark:border-gray-800">
            <span className="text-sm text-gray-600 dark:text-gray-400">Message Bus</span>
            <span className="flex items-center gap-2 text-sm">
              <span className="w-2 h-2 rounded-full bg-green-500" />
              {health?.message_bus || 0} sessions
            </span>
          </div>
          <div className="flex items-center justify-between py-2 border-b border-gray-100 dark:border-gray-800">
            <span className="text-sm text-gray-600 dark:text-gray-400">Orchestrator</span>
            <span className="flex items-center gap-2 text-sm">
              <span className="w-2 h-2 rounded-full bg-green-500" />
              Ready
            </span>
          </div>
          <div className="flex items-center justify-between py-2">
            <span className="text-sm text-gray-600 dark:text-gray-400">LLM Providers</span>
            <span className="flex items-center gap-2 text-sm">
              <span className="w-2 h-2 rounded-full bg-green-500" />
              {providers?.total || 0} connected
            </span>
          </div>
        </div>
      </div>
    </div>
  );
}
