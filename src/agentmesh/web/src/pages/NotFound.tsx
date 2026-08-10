import { Link, useLocation, useNavigate } from 'react-router-dom';
import { ArrowLeft, Compass, LayoutDashboard } from 'lucide-react';
import { ROUTES } from '../utils/constants';

const suggestions = [
  { to: ROUTES.dashboard, label: 'Dashboard' },
  { to: ROUTES.agents, label: 'Agents' },
  { to: ROUTES.workflows, label: 'Workflows' },
  { to: ROUTES.messages, label: 'Messages' },
  { to: ROUTES.tools, label: 'Tools' },
  { to: ROUTES.settings, label: 'Settings' },
];

export default function NotFound() {
  const location = useLocation();
  const navigate = useNavigate();

  return (
    <div className="flex items-center justify-center min-h-full p-6">
      <div className="w-full max-w-lg text-center">
        <div className="mx-auto w-20 h-20 rounded-full bg-primary-50 dark:bg-primary-900/30 flex items-center justify-center">
          <Compass className="w-10 h-10 text-primary-500" />
        </div>

        <p className="mt-6 text-5xl font-bold text-gray-900 dark:text-gray-100">404</p>
        <h2 className="mt-2 text-xl font-semibold text-gray-900 dark:text-gray-100">
          Page not found
        </h2>
        <p className="mt-2 text-sm text-gray-500 dark:text-gray-400">
          Nothing is routed to{' '}
          <span className="font-mono text-gray-700 dark:text-gray-300">{location.pathname}</span>.
        </p>

        <div className="mt-6 flex items-center justify-center gap-3">
          <button
            onClick={() => navigate(-1)}
            className="flex items-center gap-2 px-4 py-2 text-sm font-medium text-gray-700 dark:text-gray-300 bg-white dark:bg-gray-800 border border-gray-300 dark:border-gray-700 rounded-lg hover:bg-gray-50 dark:hover:bg-gray-700 transition-colors"
          >
            <ArrowLeft className="w-4 h-4" /> Go back
          </button>
          <Link
            to={ROUTES.dashboard}
            className="flex items-center gap-2 px-4 py-2 text-sm font-medium text-white bg-primary-600 rounded-lg hover:bg-primary-700 transition-colors"
          >
            <LayoutDashboard className="w-4 h-4" /> Dashboard
          </Link>
        </div>

        <div className="mt-8 pt-6 border-t border-gray-200 dark:border-gray-800">
          <p className="text-xs font-medium text-gray-500 uppercase tracking-wide">
            Jump to a section
          </p>
          <div className="mt-3 flex flex-wrap justify-center gap-2">
            {suggestions.map(item => (
              <Link
                key={item.to}
                to={item.to}
                className="px-3 py-1.5 text-sm rounded-lg bg-gray-100 dark:bg-gray-800 text-gray-600 dark:text-gray-400 hover:bg-primary-50 hover:text-primary-700 dark:hover:bg-primary-900/20 dark:hover:text-primary-400 transition-colors"
              >
                {item.label}
              </Link>
            ))}
          </div>
        </div>
      </div>
    </div>
  );
}
