import { useLocation } from 'react-router-dom';
import { ChevronRight, Home, Bell, LogOut, User } from 'lucide-react';
import { useState, useRef, useEffect } from 'react';

interface BreadcrumbItem {
  label: string;
  path: string;
}

interface HeaderProps {
  extra?: React.ReactNode;
}

const routeLabels: Record<string, string> = {
  '/': 'Dashboard',
  '/agents': 'Agents',
  '/workflows': 'Workflows',
  '/messages': 'Messages',
  '/tools': 'Tools',
  '/settings': 'Settings',
};

export default function Header({ extra }: HeaderProps) {
  const location = useLocation();
  const [userMenuOpen, setUserMenuOpen] = useState(false);
  const menuRef = useRef<HTMLDivElement>(null);

  useEffect(() => {
    function handleClickOutside(e: MouseEvent) {
      if (menuRef.current && !menuRef.current.contains(e.target as Node)) {
        setUserMenuOpen(false);
      }
    }
    document.addEventListener('mousedown', handleClickOutside);
    return () => document.removeEventListener('mousedown', handleClickOutside);
  }, []);

  // Build breadcrumbs
  const pathParts = location.pathname.split('/').filter(Boolean);
  const breadcrumbs: BreadcrumbItem[] = [{ label: 'Home', path: '/' }];

  if (pathParts.length > 0) {
    let currentPath = '';
    pathParts.forEach(part => {
      currentPath += `/${part}`;
      breadcrumbs.push({
        label: routeLabels[currentPath] || part.charAt(0).toUpperCase() + part.slice(1),
        path: currentPath,
      });
    });
  }

  return (
    <header className="bg-white dark:bg-gray-900 border-b border-gray-200 dark:border-gray-800 px-6 py-3">
      <div className="flex items-center justify-between">
        {/* Breadcrumb */}
        <nav className="flex items-center gap-1.5 text-sm">
          {breadcrumbs.map((crumb, index) => (
            <span key={crumb.path} className="flex items-center gap-1.5">
              {index > 0 && <ChevronRight className="w-4 h-4 text-gray-400" />}
              {index === 0 ? (
                <Home className="w-4 h-4 text-gray-400" />
              ) : null}
              <span className={index === breadcrumbs.length - 1
                ? 'font-medium text-gray-900 dark:text-gray-100'
                : 'text-gray-500 dark:text-gray-400'
              }>
                {crumb.label}
              </span>
            </span>
          ))}
        </nav>

        {/* Right section */}
        <div className="flex items-center gap-3">
          {extra}

          {/* Notification */}
          <button className="p-2 rounded-lg text-gray-500 hover:text-gray-700 dark:text-gray-400 dark:hover:text-gray-200 hover:bg-gray-100 dark:hover:bg-gray-800 transition-colors relative">
            <Bell className="w-5 h-5" />
            <span className="absolute top-1.5 right-1.5 w-2 h-2 rounded-full bg-red-500" />
          </button>

          {/* User Menu */}
          <div className="relative" ref={menuRef}>
            <button
              onClick={() => setUserMenuOpen(!userMenuOpen)}
              className="flex items-center gap-2 p-1.5 rounded-lg hover:bg-gray-100 dark:hover:bg-gray-800 transition-colors"
            >
              <div className="w-8 h-8 rounded-full bg-primary-100 dark:bg-primary-900/30 flex items-center justify-center">
                <User className="w-4 h-4 text-primary-600 dark:text-primary-400" />
              </div>
            </button>

            {userMenuOpen && (
              <div className="absolute right-0 mt-2 w-48 bg-white dark:bg-gray-800 rounded-lg shadow-lg border border-gray-200 dark:border-gray-700 py-1 z-50">
                <div className="px-3 py-2 border-b border-gray-100 dark:border-gray-700">
                  <p className="text-sm font-medium text-gray-900 dark:text-gray-100">Admin</p>
                  <p className="text-xs text-gray-500">admin@agentmesh.local</p>
                </div>
                <button
                  onClick={() => setUserMenuOpen(false)}
                  className="flex items-center gap-2 w-full px-3 py-2 text-sm text-gray-700 dark:text-gray-300 hover:bg-gray-100 dark:hover:bg-gray-700"
                >
                  <LogOut className="w-4 h-4" /> Sign Out
                </button>
              </div>
            )}
          </div>
        </div>
      </div>
    </header>
  );
}
