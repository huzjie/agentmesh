import { Wifi, WifiOff, RefreshCw, Loader2 } from 'lucide-react';
import { useState, useEffect } from 'react';

type ConnectionState = 'connected' | 'connecting' | 'disconnected' | 'reconnecting';

interface WebSocketStatusProps {
  state: ConnectionState;
  onReconnect: () => void;
  lastEvent?: string;
  latency?: number;
  className?: string;
}

const stateConfig: Record<ConnectionState, { icon: typeof Wifi; color: string; bg: string; label: string }> = {
  connected: { icon: Wifi, color: 'text-green-500', bg: 'bg-green-50 dark:bg-green-900/20', label: 'Connected' },
  connecting: { icon: WifiOff, color: 'text-amber-500', bg: 'bg-amber-50 dark:bg-amber-900/20', label: 'Connecting...' },
  reconnecting: { icon: RefreshCw, color: 'text-blue-500', bg: 'bg-blue-50 dark:bg-blue-900/20', label: 'Reconnecting...' },
  disconnected: { icon: WifiOff, color: 'text-red-500', bg: 'bg-red-50 dark:bg-red-900/20', label: 'Disconnected' },
};

export default function WebSocketStatus({
  state,
  onReconnect,
  lastEvent,
  latency,
  className = '',
}: WebSocketStatusProps) {
  const config = stateConfig[state];
  const Icon = config.icon;
  const isReconnecting = state === 'reconnecting' || state === 'connecting';

  return (
    <div className={`flex items-center gap-3 px-3 py-2 rounded-lg ${config.bg} border ${config.color}/20 ${className}`}>
      <div className={`relative ${isReconnecting ? 'animate-spin' : ''}`}>
        <Icon className={`w-4 h-4 ${config.color}`} />
      </div>

      <div className="flex-1 min-w-0">
        <span className={`text-sm font-medium ${config.color}`}>{config.label}</span>
        {latency !== undefined && state === 'connected' && (
          <span className="text-xs text-gray-400 ml-2">{latency}ms</span>
        )}
        {lastEvent && (
          <p className="text-xs text-gray-400 truncate">{lastEvent}</p>
        )}
      </div>

      {state === 'disconnected' && (
        <button
          onClick={onReconnect}
          className="flex items-center gap-1 px-2.5 py-1 text-xs font-medium text-white bg-primary-600 hover:bg-primary-700 rounded-md transition-colors"
        >
          <RefreshCw className="w-3 h-3" />
          Reconnect
        </button>
      )}

      {isReconnecting && (
        <Loader2 className="w-4 h-4 animate-spin text-gray-400" />
      )}
    </div>
  );
}
