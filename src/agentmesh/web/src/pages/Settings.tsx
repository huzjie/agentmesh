import { useQuery } from '@tanstack/react-query';
import { Settings, Key, Database, Radio, Cpu } from 'lucide-react';

const API_BASE = '/api/v1';
async function fetchJSON(url: string) {
  const res = await fetch(`${API_BASE}${url}`);
  return res.json();
}

export default function SettingsPage() {
  const { data: health } = useQuery({ queryKey: ['health'], queryFn: () => fetchJSON('/health'), refetchInterval: 5000 });
  const { data: providers } = useQuery({ queryKey: ['providers'], queryFn: () => fetchJSON('/providers') });

  return (
    <div className="p-6 space-y-6">
      <div>
        <h2 className="text-2xl font-bold text-gray-900 dark:text-gray-100">Settings</h2>
        <p className="text-gray-500 mt-1">System configuration and status</p>
      </div>

      {/* System Status */}
      <div className="bg-white dark:bg-gray-900 rounded-xl p-6 border border-gray-200 dark:border-gray-800">
        <div className="flex items-center gap-2 mb-4">
          <Settings className="w-5 h-5 text-primary-500" />
          <h3 className="text-lg font-semibold text-gray-900 dark:text-gray-100">System Status</h3>
        </div>
        <div className="space-y-3">
          <div className="flex justify-between py-2 border-b border-gray-100 dark:border-gray-800">
            <span className="text-sm text-gray-600 dark:text-gray-400">Version</span>
            <span className="text-sm font-mono text-gray-900 dark:text-gray-100">{health?.version || '1.0.0'}</span>
          </div>
          <div className="flex justify-between py-2 border-b border-gray-100 dark:border-gray-800">
            <span className="text-sm text-gray-600 dark:text-gray-400">API Status</span>
            <span className={`text-sm font-medium ${health?.status === 'healthy' ? 'text-green-600' : 'text-red-600'}`}>
              {health?.status || 'unknown'}
            </span>
          </div>
          <div className="flex justify-between py-2 border-b border-gray-100 dark:border-gray-800">
            <span className="text-sm text-gray-600 dark:text-gray-400">Message Bus Sessions</span>
            <span className="text-sm font-mono">{health?.message_bus || 0}</span>
          </div>
          <div className="flex justify-between py-2">
            <span className="text-sm text-gray-600 dark:text-gray-400">Server Time</span>
            <span className="text-sm font-mono">{health?.timestamp ? new Date(health.timestamp).toLocaleString() : '-'}</span>
          </div>
        </div>
      </div>

      {/* Providers */}
      <div className="bg-white dark:bg-gray-900 rounded-xl p-6 border border-gray-200 dark:border-gray-800">
        <div className="flex items-center gap-2 mb-4">
          <Cpu className="w-5 h-5 text-primary-500" />
          <h3 className="text-lg font-semibold text-gray-900 dark:text-gray-100">LLM Providers</h3>
        </div>
        <div className="space-y-2">
          {(providers?.providers || ['openai', 'anthropic', 'deepseek', 'local']).map((p: string) => (
            <div key={p} className="flex items-center justify-between py-2 px-3 bg-gray-50 dark:bg-gray-800 rounded-lg">
              <span className="text-sm font-medium capitalize text-gray-900 dark:text-gray-100">{p}</span>
              <span className="flex items-center gap-1.5 text-xs text-green-600">
                <span className="w-2 h-2 rounded-full bg-green-500" /> Connected
              </span>
            </div>
          ))}
        </div>
      </div>

      {/* Configuration Info */}
      <div className="bg-white dark:bg-gray-900 rounded-xl p-6 border border-gray-200 dark:border-gray-800">
        <div className="flex items-center gap-2 mb-4">
          <Database className="w-5 h-5 text-primary-500" />
          <h3 className="text-lg font-semibold text-gray-900 dark:text-gray-100">Configuration</h3>
        </div>
        <div className="grid grid-cols-2 gap-4 text-sm">
          <div className="p-3 bg-gray-50 dark:bg-gray-800 rounded-lg">
            <p className="text-gray-500">Config Path</p>
            <p className="font-mono text-gray-900 dark:text-gray-100">config/default.yaml</p>
          </div>
          <div className="p-3 bg-gray-50 dark:bg-gray-800 rounded-lg">
            <p className="text-gray-500">Log Level</p>
            <p className="font-mono text-gray-900 dark:text-gray-100">INFO</p>
          </div>
          <div className="p-3 bg-gray-50 dark:bg-gray-800 rounded-lg">
            <p className="text-gray-500">Database</p>
            <p className="font-mono text-gray-900 dark:text-gray-100">PostgreSQL + pgvector</p>
          </div>
          <div className="p-3 bg-gray-50 dark:bg-gray-800 rounded-lg">
            <p className="text-gray-500">Message Bus</p>
            <p className="font-mono text-gray-900 dark:text-gray-100">Redis / In-Memory</p>
          </div>
        </div>
      </div>
    </div>
  );
}
