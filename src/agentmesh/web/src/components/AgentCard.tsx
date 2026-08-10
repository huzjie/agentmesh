import { User, MoreVertical, MessageCircle, Trash2 } from 'lucide-react';
import { useState, useRef, useEffect } from 'react';
import StatusBadge, { StatusType } from './StatusBadge';

interface AgentCardProps {
  agentId: string;
  name: string;
  role: string;
  status: StatusType;
  model?: string;
  provider?: string;
  lastActive?: string;
  onMessage?: (agentId: string) => void;
  onDelete?: (agentId: string) => void;
}

export default function AgentCard({
  agentId,
  name,
  role,
  status,
  model,
  provider,
  lastActive,
  onMessage,
  onDelete,
}: AgentCardProps) {
  const [menuOpen, setMenuOpen] = useState(false);
  const menuRef = useRef<HTMLDivElement>(null);

  useEffect(() => {
    function handleClickOutside(e: MouseEvent) {
      if (menuRef.current && !menuRef.current.contains(e.target as Node)) {
        setMenuOpen(false);
      }
    }
    document.addEventListener('mousedown', handleClickOutside);
    return () => document.removeEventListener('mousedown', handleClickOutside);
  }, []);

  return (
    <div className="bg-white dark:bg-gray-900 rounded-xl border border-gray-200 dark:border-gray-800 p-5 hover:shadow-md transition-shadow">
      <div className="flex items-start justify-between">
        <div className="flex items-center gap-3">
          <div className="w-10 h-10 rounded-full bg-primary-50 dark:bg-primary-900/30 flex items-center justify-center">
            <User className="w-5 h-5 text-primary-600 dark:text-primary-400" />
          </div>
          <div>
            <h3 className="text-sm font-semibold text-gray-900 dark:text-gray-100">{name}</h3>
            <p className="text-xs text-gray-500 font-mono">{agentId.slice(0, 12)}...</p>
          </div>
        </div>

        <div className="relative" ref={menuRef}>
          <button
            onClick={() => setMenuOpen(!menuOpen)}
            className="p-1.5 rounded-lg text-gray-400 hover:text-gray-600 dark:hover:text-gray-300 hover:bg-gray-100 dark:hover:bg-gray-800 transition-colors"
          >
            <MoreVertical className="w-4 h-4" />
          </button>

          {menuOpen && (
            <div className="absolute right-0 mt-1 w-40 bg-white dark:bg-gray-800 rounded-lg shadow-lg border border-gray-200 dark:border-gray-700 py-1 z-10">
              {onMessage && (
                <button
                  onClick={() => { onMessage(agentId); setMenuOpen(false); }}
                  className="flex items-center gap-2 w-full px-3 py-2 text-sm text-gray-700 dark:text-gray-300 hover:bg-gray-100 dark:hover:bg-gray-700"
                >
                  <MessageCircle className="w-4 h-4" /> Send Message
                </button>
              )}
              {onDelete && (
                <button
                  onClick={() => { onDelete(agentId); setMenuOpen(false); }}
                  className="flex items-center gap-2 w-full px-3 py-2 text-sm text-red-600 dark:text-red-400 hover:bg-red-50 dark:hover:bg-red-900/20"
                >
                  <Trash2 className="w-4 h-4" /> Delete
                </button>
              )}
            </div>
          )}
        </div>
      </div>

      <div className="mt-4 flex items-center gap-3">
        <StatusBadge status={status} />
        <span className="inline-flex px-2 py-0.5 text-xs font-medium rounded-full bg-gray-100 dark:bg-gray-800 text-gray-600 dark:text-gray-400">
          {role}
        </span>
      </div>

      {(model || provider) && (
        <div className="mt-3 pt-3 border-t border-gray-100 dark:border-gray-800">
          <div className="flex items-center gap-2 text-xs text-gray-500">
            <span>{provider || 'N/A'}</span>
            {model && <span className="text-gray-300 dark:text-gray-600">/</span>}
            {model && <span>{model}</span>}
          </div>
        </div>
      )}

      {lastActive && (
        <p className="mt-2 text-xs text-gray-400">Last active: {lastActive}</p>
      )}
    </div>
  );
}
