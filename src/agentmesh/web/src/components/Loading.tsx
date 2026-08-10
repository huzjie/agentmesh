import { Loader2 } from 'lucide-react';

export type LoadingSize = 'sm' | 'md' | 'lg';

interface LoadingProps {
  /** Text rendered next to / below the spinner. */
  label?: string;
  size?: LoadingSize;
  /** Center the spinner in a tall block instead of rendering inline. */
  fullPage?: boolean;
  className?: string;
}

const spinnerSizes: Record<LoadingSize, string> = {
  sm: 'w-4 h-4',
  md: 'w-6 h-6',
  lg: 'w-10 h-10',
};

const textSizes: Record<LoadingSize, string> = {
  sm: 'text-xs',
  md: 'text-sm',
  lg: 'text-base',
};

export default function Loading({
  label = 'Loading...',
  size = 'md',
  fullPage = false,
  className = '',
}: LoadingProps) {
  const spinner = (
    <div className={`flex items-center gap-2 ${className}`}>
      <Loader2 className={`${spinnerSizes[size]} text-primary-500 animate-spin`} />
      {label && <span className={`${textSizes[size]} text-gray-500 dark:text-gray-400`}>{label}</span>}
    </div>
  );

  if (!fullPage) return spinner;

  return (
    <div className="flex items-center justify-center py-20 w-full">
      <div className="flex flex-col items-center gap-3">
        <Loader2 className="w-10 h-10 text-primary-500 animate-spin" />
        {label && <p className="text-sm text-gray-500 dark:text-gray-400">{label}</p>}
      </div>
    </div>
  );
}

/** Grey placeholder block used while a card's content is loading. */
export function Skeleton({ className = '' }: { className?: string }) {
  return <div className={`animate-pulse rounded bg-gray-200 dark:bg-gray-800 ${className}`} />;
}

/** A skeleton shaped like a table body, for use inside `<tbody>`. */
export function SkeletonRows({ rows = 5, columns = 4 }: { rows?: number; columns?: number }) {
  return (
    <>
      {Array.from({ length: rows }).map((_, rowIndex) => (
        <tr key={rowIndex} className="border-b border-gray-100 dark:border-gray-800">
          {Array.from({ length: columns }).map((__, colIndex) => (
            <td key={colIndex} className="px-6 py-4">
              <Skeleton className="h-3 w-full max-w-[160px]" />
            </td>
          ))}
        </tr>
      ))}
    </>
  );
}
