/**
 * Dashboard metric polling.
 *
 * `metricsApi.summary()` fans out across the counter endpoints; this hook
 * polls it, keeps a rolling in-memory history for the charts and exposes the
 * derived tiles.
 */

import { useEffect, useRef, useState } from 'react';
import { useQuery } from '@tanstack/react-query';
import { metricsApi, systemApi } from '../services/api';
import { POLL_INTERVALS } from '../utils/constants';
import { useWebSocketEvent } from './useWebSocket';
import type { HealthResponse, Metrics, MetricsPoint } from '../utils/types';

export const metricsKeys = {
  summary: ['metrics', 'summary'] as const,
  health: ['metrics', 'health'] as const,
};

/** How many samples the sparkline history keeps. */
const HISTORY_SIZE = 24;

export interface UseMetricsResult {
  metrics: Metrics | undefined;
  health: HealthResponse | undefined;
  /** Rolling samples collected while the dashboard is mounted. */
  history: MetricsPoint[];
  isLoading: boolean;
  isFetching: boolean;
  error: Error | null;
  refetch: () => void;
}

export interface UseMetricsOptions {
  /** Poll interval, ms. Defaults to `POLL_INTERVALS.metrics`. */
  interval?: number;
  /** Set false to freeze polling (e.g. when the panel is hidden). */
  enabled?: boolean;
}

export function useMetrics(options: UseMetricsOptions = {}): UseMetricsResult {
  const { interval = POLL_INTERVALS.metrics, enabled = true } = options;

  const [history, setHistory] = useState<MetricsPoint[]>([]);
  const lastSampleRef = useRef<string | null>(null);

  const summaryQuery = useQuery({
    queryKey: metricsKeys.summary,
    queryFn: ({ signal }) => metricsApi.summary(signal),
    refetchInterval: enabled ? interval : false,
    enabled,
  });

  const healthQuery = useQuery({
    queryKey: metricsKeys.health,
    queryFn: ({ signal }) => systemApi.health(signal),
    refetchInterval: enabled ? interval : false,
    enabled,
  });

  // Append one history sample per successful poll.
  useEffect(() => {
    const metrics = summaryQuery.data;
    if (!metrics || metrics.updated_at === lastSampleRef.current) return;
    lastSampleRef.current = metrics.updated_at;

    const point: MetricsPoint = {
      time: new Date(metrics.updated_at).toLocaleTimeString(undefined, {
        hour: '2-digit',
        minute: '2-digit',
        hour12: false,
      }),
      agents: metrics.agents,
      messages: metrics.messages,
      workflows: metrics.workflows,
    };

    setHistory(prev => [...prev, point].slice(-HISTORY_SIZE));
  }, [summaryQuery.data]);

  // The backend can push counter deltas; refresh immediately when it does.
  useWebSocketEvent('metrics.updated', () => {
    void summaryQuery.refetch();
  });

  return {
    metrics: summaryQuery.data,
    health: healthQuery.data,
    history,
    isLoading: summaryQuery.isLoading,
    isFetching: summaryQuery.isFetching || healthQuery.isFetching,
    error: summaryQuery.error ?? healthQuery.error,
    refetch: () => {
      void summaryQuery.refetch();
      void healthQuery.refetch();
    },
  };
}

export default useMetrics;
