import { Users, MessageCircle, Search } from 'lucide-react';
import { useState } from 'react';
import StatusBadge, { StatusType } from './StatusBadge';

interface PeerAgent {
  agentId: string;
  name: string;
  role: string;
  status: StatusType;
  lastSeen?: string;
}

interface PeerListProps {
  peers: PeerAgent[];
  onMessage: (agentId: string) => void;
  loading?: boolean;
  className?: string;
}

export default function PeerList({ peers, onMessage, loading = false, className = '' }: PeerListProps) {
  const [search, setSearch] = useState('');

  const filtered = peers.filter(peer =>
    peer.name.toLowerCase().includes(search.toLowerCase()) ||
    peer.agentId.toLowerCase().includes(search.toLowerCase()) ||
    peer.role.toLowerCase().includes(search.toLowerCase())
  );

  return (
    <div className={`bg-white dark:bg-gray-900 rounded-xl border border-gray-200 dark:border-gray-800 ${className}`}>
      <div className="p-4 border-b border-gray-200 dark:border-gray-800">
        <h3 className="text-sm font-semibold text-gray-700 dark:text-gray-300 flex items-center gap-2">
          <Users className="w-4 h-4" />
          Peer Agents
          {peers.length > 0 && (
            <span className="text-xs text-gray-400 font-normal ml-1">({peers.length})</span>
          )}
        </h3>
      </div>

      {/* Search */}
      <div className="px-4 py-2">
        <div className="relative">
          <Search className="absolute left-3 top-1/2 -translate-y-1/2 w-4 h-4 text-gray-400" />
          <input
            type="text"
            value={search}
            onChange={e => setSearch(e.target.value)}
            placeholder="Search peers..."
            className="w-full pl-9 pr-3 py-2 bg-gray-50 dark:bg-gray-800 border border-gray-200 dark:border-gray-700 rounded-lg text-sm text-gray-900 dark:text-gray-100 placeholder-gray-400 focus:border-primary-400 focus:ring-1 focus:ring-primary-400 outline-none"
          />
        </div>
      </div>

      {/* Peer List */}
      <div className="divide-y divide-gray-100 dark:divide-gray-800 max-h-80 overflow-y-auto">
        {loading && (
          <div className="px-4 py-8 text-center text-sm text-gray-400">
            <div className="animate-pulse space-y-3">
              {[1, 2, 3].map(i => (
                <div key={i} className="flex items-center gap-3">
                  <div className="w-8 h-8 rounded-full bg-gray-200 dark:bg-gray-700" />
                  <div className="flex-1 space-y-1.5">
                    <div className="h-3 bg-gray-200 dark:bg-gray-700 rounded w-24" />
                    <div className="h-2.5 bg-gray-100 dark:bg-gray-800 rounded w-16" />
                  </div>
                </div>
              ))}
            </div>
          </div>
        )}

        {!loading && filtered.length === 0 && (
          <div className="px-4 py-8 text-center text-sm text-gray-400">
            {search ? 'No matching peers found.' : 'No peers connected.'}
          </div>
        )}

        {!loading && filtered.map(peer => (
          <div key={peer.agentId} className="px-4 py-3 hover:bg-gray-50 dark:hover:bg-gray-800/50 transition-colors">
            <div className="flex items-center gap-3">
              <div className="w-8 h-8 rounded-full bg-primary-50 dark:bg-primary-900/30 flex items-center justify-center flex-shrink-0">
                <Users className="w-4 h-4 text-primary-600 dark:text-primary-400" />
              </div>

              <div className="flex-1 min-w-0">
                <div className="flex items-center gap-2">
                  <span className="text-sm font-medium text-gray-900 dark:text-gray-100 truncate">{peer.name}</span>
                  <StatusBadge status={peer.status} />
                </div>
                <div className="flex items-center gap-2 mt-0.5">
                  <span className="text-xs text-gray-400 font-mono truncate">{peer.agentId.slice(0, 12)}...</span>
                  <span className="text-xs text-gray-300 dark:text-gray-600">·</span>
                  <span className="text-xs text-gray-400 capitalize">{peer.role}</span>
                </div>
                {peer.lastSeen && (
                  <p className="text-xs text-gray-400 mt-0.5">Seen {peer.lastSeen}</p>
                )}
              </div>

              <button
                onClick={() => onMessage(peer.agentId)}
                className="flex-shrink-0 p-2 rounded-lg text-gray-400 hover:text-primary-500 hover:bg-primary-50 dark:hover:bg-primary-900/20 transition-colors"
                title={`Message ${peer.name}`}
              >
                <MessageCircle className="w-4 h-4" />
              </button>
            </div>
          </div>
        ))}
      </div>
    </div>
  );
}
