/**
 * Date / number / text formatting helpers plus the small projection
 * functions that bridge wire types onto component view-models.
 */

import type {
  AgentStatus,
  BadgeStatus,
  LogMessage,
  Message,
  WorkflowStatus,
} from './types';

/* ------------------------------------------------------------------ */
/* Dates                                                               */
/* ------------------------------------------------------------------ */

function toDate(value: string | number | Date | null | undefined): Date | null {
  if (value === null || value === undefined || value === '') return null;
  const date = value instanceof Date ? value : new Date(value);
  return Number.isNaN(date.getTime()) ? null : date;
}

/** `2026-08-10` */
export function formatDate(value: string | number | Date | null | undefined, fallback = '—'): string {
  const date = toDate(value);
  if (!date) return fallback;
  return date.toLocaleDateString(undefined, {
    year: 'numeric',
    month: '2-digit',
    day: '2-digit',
  });
}

/** `14:03:22` */
export function formatTime(value: string | number | Date | null | undefined, fallback = '—'): string {
  const date = toDate(value);
  if (!date) return fallback;
  return date.toLocaleTimeString(undefined, {
    hour: '2-digit',
    minute: '2-digit',
    second: '2-digit',
    hour12: false,
  });
}

/** `2026-08-10 14:03:22` */
export function formatDateTime(
  value: string | number | Date | null | undefined,
  fallback = '—',
): string {
  const date = toDate(value);
  if (!date) return fallback;
  return `${formatDate(date)} ${formatTime(date)}`;
}

/** `3m ago`, `in 2h`, `just now` */
export function formatRelativeTime(
  value: string | number | Date | null | undefined,
  fallback = '—',
): string {
  const date = toDate(value);
  if (!date) return fallback;

  const deltaMs = date.getTime() - Date.now();
  const abs = Math.abs(deltaMs);

  if (abs < 10_000) return 'just now';

  const units: Array<[label: string, ms: number]> = [
    ['y', 365 * 24 * 3600_000],
    ['mo', 30 * 24 * 3600_000],
    ['d', 24 * 3600_000],
    ['h', 3600_000],
    ['m', 60_000],
    ['s', 1000],
  ];

  for (const [label, ms] of units) {
    if (abs >= ms) {
      const amount = Math.floor(abs / ms);
      return deltaMs < 0 ? `${amount}${label} ago` : `in ${amount}${label}`;
    }
  }
  return 'just now';
}

/** Milliseconds → `1.2s`, `3m 04s`, `450ms`. */
export function formatDuration(ms: number | null | undefined, fallback = '—'): string {
  if (ms === null || ms === undefined || Number.isNaN(ms)) return fallback;
  if (ms < 1000) return `${Math.round(ms)}ms`;

  const totalSeconds = ms / 1000;
  if (totalSeconds < 60) return `${totalSeconds.toFixed(1)}s`;

  const minutes = Math.floor(totalSeconds / 60);
  const seconds = Math.floor(totalSeconds % 60);
  if (minutes < 60) return `${minutes}m ${String(seconds).padStart(2, '0')}s`;

  const hours = Math.floor(minutes / 60);
  return `${hours}h ${String(minutes % 60).padStart(2, '0')}m`;
}

/** Duration between two ISO timestamps. */
export function formatElapsed(
  start: string | Date | null | undefined,
  end?: string | Date | null,
  fallback = '—',
): string {
  const from = toDate(start);
  if (!from) return fallback;
  const to = toDate(end) ?? new Date();
  return formatDuration(to.getTime() - from.getTime(), fallback);
}

/* ------------------------------------------------------------------ */
/* Numbers                                                             */
/* ------------------------------------------------------------------ */

export function formatNumber(value: number | null | undefined, fallback = '0'): string {
  if (value === null || value === undefined || Number.isNaN(value)) return fallback;
  return value.toLocaleString();
}

/** `1.2K`, `3.4M` */
export function formatCompactNumber(value: number | null | undefined, fallback = '0'): string {
  if (value === null || value === undefined || Number.isNaN(value)) return fallback;
  const abs = Math.abs(value);
  if (abs < 1000) return String(value);
  if (abs < 1_000_000) return `${(value / 1000).toFixed(1).replace(/\.0$/, '')}K`;
  if (abs < 1_000_000_000) return `${(value / 1_000_000).toFixed(1).replace(/\.0$/, '')}M`;
  return `${(value / 1_000_000_000).toFixed(1).replace(/\.0$/, '')}B`;
}

export function formatBytes(bytes: number | null | undefined, fallback = '0 B'): string {
  if (bytes === null || bytes === undefined || Number.isNaN(bytes)) return fallback;
  if (bytes === 0) return '0 B';
  const units = ['B', 'KB', 'MB', 'GB', 'TB'];
  const exp = Math.min(Math.floor(Math.log(Math.abs(bytes)) / Math.log(1024)), units.length - 1);
  return `${(bytes / 1024 ** exp).toFixed(exp === 0 ? 0 : 1)} ${units[exp]}`;
}

export function formatPercent(
  value: number | null | undefined,
  digits = 1,
  fallback = '—',
): string {
  if (value === null || value === undefined || Number.isNaN(value)) return fallback;
  return `${(value * 100).toFixed(digits)}%`;
}

/** Tokens with a thousands separator plus a `tok` suffix. */
export function formatTokens(value: number | null | undefined): string {
  return `${formatCompactNumber(value)} tok`;
}

/* ------------------------------------------------------------------ */
/* Text                                                                */
/* ------------------------------------------------------------------ */

export function truncate(value: string | null | undefined, max = 60): string {
  if (!value) return '';
  return value.length <= max ? value : `${value.slice(0, max - 1)}…`;
}

/** Shorten an identifier for table cells: `agent-1a2b3c4d…`. */
export function truncateId(value: string | null | undefined, head = 12): string {
  if (!value) return '—';
  return value.length <= head ? value : `${value.slice(0, head)}…`;
}

export function capitalize(value: string | null | undefined): string {
  if (!value) return '';
  return value.charAt(0).toUpperCase() + value.slice(1);
}

/** `snake_case` / `kebab-case` → `Title Case`. */
export function titleCase(value: string | null | undefined): string {
  if (!value) return '';
  return value
    .split(/[_\-\s]+/)
    .filter(Boolean)
    .map(capitalize)
    .join(' ');
}

/** Pretty-print any value as JSON, falling back to `String(value)`. */
export function formatJSON(value: unknown, indent = 2): string {
  if (typeof value === 'string') {
    try {
      return JSON.stringify(JSON.parse(value), null, indent);
    } catch {
      return value;
    }
  }
  try {
    return JSON.stringify(value, null, indent);
  } catch {
    return String(value);
  }
}

/* ------------------------------------------------------------------ */
/* Domain projections                                                  */
/* ------------------------------------------------------------------ */

/**
 * Project the backend's 7-value `AgentStatus` (or 6-value `WorkflowStatus`)
 * onto the 4-value union accepted by `<StatusBadge />`.
 */
export function toBadgeStatus(status: AgentStatus | WorkflowStatus | string | undefined): BadgeStatus {
  switch (status) {
    case 'running':
      return 'running';
    case 'completed':
      return 'completed';
    case 'failed':
    case 'error':
      return 'failed';
    case 'waiting':
    case 'paused':
    case 'pending':
    case 'partial':
      return 'running';
    default:
      return 'idle';
  }
}

/** Extract a printable string out of `AgentMessage.content` (typed `Any`). */
export function messageContentToText(content: unknown): string {
  if (content === null || content === undefined) return '';
  if (typeof content === 'string') return content;
  if (typeof content === 'number' || typeof content === 'boolean') return String(content);
  if (typeof content === 'object') {
    const record = content as Record<string, unknown>;
    for (const key of ['text', 'output', 'message', 'result']) {
      if (typeof record[key] === 'string') return record[key] as string;
    }
  }
  return formatJSON(content);
}

/** Map a wire `Message` onto the `<MessageLog />` view-model. */
export function toLogMessage(message: Message): LogMessage {
  const role: LogMessage['role'] =
    message.message_type === 'task' || message.message_type === 'query'
      ? 'user'
      : message.message_type === 'notification' ||
          message.message_type === 'heartbeat' ||
          message.message_type === 'error'
        ? 'system'
        : 'agent';

  return {
    id: message.message_id,
    sender: message.sender_id,
    role,
    content: messageContentToText(message.content),
    timestamp: message.created_at,
    status: message.message_type === 'error' ? 'failed' : undefined,
  };
}

export function toLogMessages(messages: Message[]): LogMessage[] {
  return messages.map(toLogMessage);
}

/* ------------------------------------------------------------------ */
/* Misc                                                                */
/* ------------------------------------------------------------------ */

/** Tiny `clsx` replacement for conditional class strings. */
export function cx(...parts: Array<string | false | null | undefined>): string {
  return parts.filter(Boolean).join(' ');
}
