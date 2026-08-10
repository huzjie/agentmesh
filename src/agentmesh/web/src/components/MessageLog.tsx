import { ArrowDown, Loader2, Clock, User, Bot } from 'lucide-react';
import { useRef, useEffect } from 'react';
import StatusBadge, { StatusType } from './StatusBadge';

interface Message {
  id: string;
  sender: string;
  role: 'user' | 'agent' | 'system';
  content: string;
  timestamp: string;
  status?: StatusType;
}

interface MessageLogProps {
  messages: Message[];
  maxHeight?: string;
  loading?: boolean;
  emptyText?: string;
}

export default function MessageLog({
  messages,
  maxHeight = '400px',
  loading = false,
  emptyText = 'No messages yet.',
}: MessageLogProps) {
  const containerRef = useRef<HTMLDivElement>(null);
  const bottomRef = useRef<HTMLDivElement>(null);

  // Auto-scroll to bottom when new messages arrive
  useEffect(() => {
    bottomRef.current?.scrollIntoView({ behavior: 'smooth' });
  }, [messages]);

  const roleIcons = {
    user: <User className="w-4 h-4" />,
    agent: <Bot className="w-4 h-4" />,
    system: <Clock className="w-4 h-4" />,
  };

  const roleColors = {
    user: 'bg-blue-50 dark:bg-blue-900/20 border-blue-200 dark:border-blue-800',
    agent: 'bg-green-50 dark:bg-green-900/20 border-green-200 dark:border-green-800',
    system: 'bg-gray-50 dark:bg-gray-800/50 border-gray-200 dark:border-gray-700',
  };

  return (
    <div className="flex flex-col">
      <div
        ref={containerRef}
        className="overflow-y-auto rounded-lg bg-white dark:bg-gray-900 border border-gray-200 dark:border-gray-800"
        style={{ maxHeight }}
      >
        <div className="p-4 space-y-3">
          {messages.length === 0 && !loading && (
            <p className="text-center text-gray-400 dark:text-gray-500 py-8 text-sm">{emptyText}</p>
          )}

          {loading && (
            <div className="flex items-center justify-center py-4">
              <Loader2 className="w-5 h-5 text-primary-500 animate-spin" />
              <span className="ml-2 text-sm text-gray-500">Loading messages...</span>
            </div>
          )}

          {messages.map(msg => (
            <div
              key={msg.id}
              className={`flex gap-3 p-3 rounded-lg border ${roleColors[msg.role]} ${msg.role === 'agent' ? 'ml-4' : msg.role === 'user' ? 'mr-4' : ''}`}
            >
              <div className="flex-shrink-0 mt-0.5">
                <div className="w-6 h-6 rounded-full bg-gray-200 dark:bg-gray-700 flex items-center justify-center text-gray-600 dark:text-gray-300">
                  {roleIcons[msg.role]}
                </div>
              </div>
              <div className="flex-1 min-w-0">
                <div className="flex items-center gap-2 mb-1">
                  <span className="text-xs font-medium text-gray-700 dark:text-gray-300">{msg.sender}</span>
                  <span className="text-xs text-gray-400">{new Date(msg.timestamp).toLocaleTimeString()}</span>
                  {msg.status && <StatusBadge status={msg.status} />}
                </div>
                <p className="text-sm text-gray-800 dark:text-gray-200 whitespace-pre-wrap break-words">{msg.content}</p>
              </div>
            </div>
          ))}

          <div ref={bottomRef} />
        </div>
      </div>

      {/* Scroll to bottom button */}
      {messages.length > 4 && (
        <button
          onClick={() => bottomRef.current?.scrollIntoView({ behavior: 'smooth' })}
          className="mt-2 self-center p-1.5 rounded-full bg-gray-100 dark:bg-gray-800 text-gray-500 hover:text-gray-700 dark:hover:text-gray-300 transition-colors"
        >
          <ArrowDown className="w-4 h-4" />
        </button>
      )}
    </div>
  );
}
