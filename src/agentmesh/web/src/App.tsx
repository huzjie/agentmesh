import { Routes, Route, NavLink } from 'react-router-dom';
import {
  LayoutDashboard,
  Users,
  GitBranch,
  MessageSquare,
  Activity,
  Settings,
  Wrench,
} from 'lucide-react';
import Dashboard from './pages/Dashboard';
import Agents from './pages/Agents';
import AgentDetail from './pages/AgentDetail';
import Workflows from './pages/Workflows';
import WorkflowDetail from './pages/WorkflowDetail';
import Messages from './pages/Messages';
import Tools from './pages/Tools';
import SettingsPage from './pages/Settings';
import NotFound from './pages/NotFound';
import ErrorBoundary from './components/ErrorBoundary';
import WebSocketStatus from './components/WebSocketStatus';
import { ToastProvider } from './components/Toast';
import { WebSocketProvider, useWebSocketContext } from './hooks/useWebSocket';
import { ROUTES } from './utils/constants';

const navItems = [
  { to: ROUTES.dashboard, icon: LayoutDashboard, label: 'Dashboard' },
  { to: ROUTES.agents, icon: Users, label: 'Agents' },
  { to: ROUTES.workflows, icon: GitBranch, label: 'Workflows' },
  { to: ROUTES.messages, icon: MessageSquare, label: 'Messages' },
  { to: ROUTES.tools, icon: Wrench, label: 'Tools' },
  { to: ROUTES.settings, icon: Settings, label: 'Settings' },
];

/** Live connection indicator in the sidebar footer. */
function ConnectionFooter() {
  const { state, latency, reconnect } = useWebSocketContext();

  return (
    <div className="p-4 border-t border-gray-200 dark:border-gray-800">
      <WebSocketStatus state={state} latency={latency} onReconnect={reconnect} />
    </div>
  );
}

function Shell() {
  return (
    <div className="flex h-screen bg-gray-50 dark:bg-gray-950">
      {/* Sidebar */}
      <aside className="w-64 bg-white dark:bg-gray-900 border-r border-gray-200 dark:border-gray-800 flex flex-col">
        <div className="p-6 border-b border-gray-200 dark:border-gray-800">
          <h1 className="text-xl font-bold text-primary-600 flex items-center gap-2">
            <Activity className="w-6 h-6" />
            AgentMesh
          </h1>
          <p className="text-xs text-gray-500 mt-1">Multi-Agent Platform</p>
        </div>

        <nav className="flex-1 p-4 space-y-1">
          {navItems.map(({ to, icon: Icon, label }) => (
            <NavLink
              key={to}
              to={to}
              end={to === ROUTES.dashboard}
              className={({ isActive }) =>
                `flex items-center gap-3 px-3 py-2.5 rounded-lg text-sm font-medium transition-colors ${
                  isActive
                    ? 'bg-primary-50 text-primary-700 dark:bg-primary-900/30 dark:text-primary-400'
                    : 'text-gray-600 hover:bg-gray-100 dark:text-gray-400 dark:hover:bg-gray-800'
                }`
              }
            >
              <Icon className="w-5 h-5" />
              {label}
            </NavLink>
          ))}
        </nav>

        <ConnectionFooter />
      </aside>

      {/* Main Content */}
      <main className="flex-1 overflow-auto">
        <ErrorBoundary name="page">
          <Routes>
            <Route path={ROUTES.dashboard} element={<Dashboard />} />
            <Route path={ROUTES.agents} element={<Agents />} />
            <Route path={ROUTES.agentDetail} element={<AgentDetail />} />
            <Route path={ROUTES.workflows} element={<Workflows />} />
            <Route path={ROUTES.workflowDetail} element={<WorkflowDetail />} />
            <Route path={ROUTES.messages} element={<Messages />} />
            <Route path={ROUTES.tools} element={<Tools />} />
            <Route path={ROUTES.settings} element={<SettingsPage />} />
            <Route path={ROUTES.notFound} element={<NotFound />} />
          </Routes>
        </ErrorBoundary>
      </main>
    </div>
  );
}

export default function App() {
  return (
    <ErrorBoundary name="app">
      <ToastProvider>
        <WebSocketProvider>
          <Shell />
        </WebSocketProvider>
      </ToastProvider>
    </ErrorBoundary>
  );
}
