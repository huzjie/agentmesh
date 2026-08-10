import { Inbox } from 'lucide-react';
import type { LucideIcon } from 'lucide-react';
import type { ReactNode } from 'react';

interface EmptyStateProps {
  title: string;
  description?: string;
  icon?: LucideIcon;
  /** Primary call to action. */
  action?: { label: string; onClick: () => void; icon?: LucideIcon };
  /** Extra content rendered below the action. */
  children?: ReactNode;
  /** Reduce vertical padding for use inside cards. */
  compact?: boolean;
  className?: string;
}

export default function EmptyState({
  title,
  description,
  icon: Icon = Inbox,
  action,
  children,
  compact = false,
  className = '',
}: EmptyStateProps) {
  const ActionIcon = action?.icon;

  return (
    <div
      className={`flex flex-col items-center justify-center text-center ${
        compact ? 'py-8' : 'py-16'
      } px-6 ${className}`}
    >
      <div
        className={`rounded-full bg-gray-100 dark:bg-gray-800 flex items-center justify-center ${
          compact ? 'w-12 h-12' : 'w-16 h-16'
        }`}
      >
        <Icon className={`${compact ? 'w-6 h-6' : 'w-8 h-8'} text-gray-400 dark:text-gray-500`} />
      </div>

      <h3 className="mt-4 text-base font-semibold text-gray-900 dark:text-gray-100">{title}</h3>

      {description && (
        <p className="mt-1.5 max-w-sm text-sm text-gray-500 dark:text-gray-400">{description}</p>
      )}

      {action && (
        <button
          onClick={action.onClick}
          className="mt-5 inline-flex items-center gap-2 px-4 py-2 text-sm font-medium text-white bg-primary-600 rounded-lg hover:bg-primary-700 transition-colors"
        >
          {ActionIcon && <ActionIcon className="w-4 h-4" />}
          {action.label}
        </button>
      )}

      {children && <div className="mt-4">{children}</div>}
    </div>
  );
}
