import { Circle, Clock, CheckCircle2, XCircle } from 'lucide-react';

export type StatusType = 'idle' | 'running' | 'completed' | 'failed';

interface StatusBadgeProps {
  status: StatusType;
  className?: string;
}

const statusConfig: Record<StatusType, { icon: typeof Circle; label: string; color: string; bg: string }> = {
  idle: { icon: Clock, label: 'Idle', color: 'text-gray-500', bg: 'bg-gray-100 dark:bg-gray-800' },
  running: { icon: Circle, label: 'Running', color: 'text-blue-500', bg: 'bg-blue-50 dark:bg-blue-900/30' },
  completed: { icon: CheckCircle2, label: 'Completed', color: 'text-green-500', bg: 'bg-green-50 dark:bg-green-900/30' },
  failed: { icon: XCircle, label: 'Failed', color: 'text-red-500', bg: 'bg-red-50 dark:bg-red-900/30' },
};

export default function StatusBadge({ status, className = '' }: StatusBadgeProps) {
  const config = statusConfig[status];
  const Icon = config.icon;

  return (
    <span className={`inline-flex items-center gap-1.5 px-2.5 py-1 rounded-full text-xs font-medium ${config.bg} ${config.color} ${className}`}>
      <Icon className="w-3.5 h-3.5" />
      {config.label}
    </span>
  );
}
