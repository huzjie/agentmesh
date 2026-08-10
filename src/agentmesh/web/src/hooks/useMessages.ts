/**
 * Cross-session message thread state.
 *
 * History comes from REST, live traffic from the WebSocket; both funnel into
 * `messagesStore` which dedupes on `message_id`.
 */

import { useCallback, useEffect, useMemo } from 'react';
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query';
import type { UseMutationResult } from '@tanstack/react-query';
import { messagesApi, sessionsApi } from '../services/api';
import { POLL_INTERVALS } from '../utils/constants';
import { toLogMessages } from '../utils/format';
import {
  BROADCAST_THREAD,
  EMPTY_MESSAGES,
  filterMessages,
  useMessagesStore,
} from '../store/messagesStore';
import { useWebSocketEvent } from './useWebSocket';
import type { LogMessage, Message, SendMessageInput, Session } from '../utils/types';

export const messageKeys = {
  all: ['messages'] as const,
  thread: (threadId: string) => ['messages', 'thread', threadId] as const,
  sessions: ['sessions'] as const,
};

export interface UseMessagesResult {
  /** Raw wire messages for the active thread (filtered). */
  messages: Message[];
  /** Same messages projected onto the `<MessageLog />` view-model. */
  logMessages: LogMessage[];
  sessions: Session[];
  threadId: string;
  unread: number;
  draft: string;
  isLoading: boolean;
  error: Error | null;
  setThreadId: (threadId: string | null) => void;
  setDraft: (value: string) => void;
  setSearch: (value: string) => void;
  refetch: () => void;
  send: UseMutationResult<Message, Error, string>;
  sendRaw: UseMutationResult<Message, Error, SendMessageInput>;
}

export interface UseMessagesOptions {
  /** Thread (session) to open initially. */
  sessionId?: string;
  /** Sender used for outbound messages from this view. */
  senderId?: string;
  /** Receiver for outbound messages; omit to broadcast. */
  receiverId?: string;
  /** How many historical messages to load. */
  limit?: number;
}

export function useMessages(options: UseMessagesOptions = {}): UseMessagesResult {
  const { sessionId, senderId = 'dashboard', receiverId, limit = 200 } = options;

  const queryClient = useQueryClient();

  const activeThreadId = useMessagesStore(state => state.activeThreadId);
  const setActiveThread = useMessagesStore(state => state.setActiveThread);
  const setThread = useMessagesStore(state => state.setThread);
  const appendMessage = useMessagesStore(state => state.appendMessage);
  const setDraftInStore = useMessagesStore(state => state.setDraft);
  const setFilters = useMessagesStore(state => state.setFilters);

  const threadId = sessionId ?? activeThreadId ?? BROADCAST_THREAD;

  // Keep the store's notion of "active" aligned with this view.
  useEffect(() => {
    setActiveThread(threadId);
  }, [threadId, setActiveThread]);

  const sessionsQuery = useQuery({
    queryKey: messageKeys.sessions,
    queryFn: ({ signal }) => sessionsApi.list(signal),
    refetchInterval: POLL_INTERVALS.messages,
  });

  const threadQuery = useQuery({
    queryKey: messageKeys.thread(threadId),
    queryFn: ({ signal }) =>
      threadId === BROADCAST_THREAD
        ? messagesApi.list({ limit }, signal)
        : messagesApi.thread(threadId, limit, signal),
    refetchInterval: POLL_INTERVALS.messages,
    retry: false,
  });

  useEffect(() => {
    if (threadQuery.data) setThread(threadId, threadQuery.data.messages);
  }, [threadQuery.data, setThread, threadId]);

  // Live inbound traffic.
  useWebSocketEvent<Message>('message.created', payload => {
    if (!payload?.message_id) return;
    appendMessage(payload);
  });

  useWebSocketEvent<Message>('message', payload => {
    if (!payload?.message_id) return;
    appendMessage(payload);
  });

  // Select the raw (stable) array, then filter inside useMemo — returning a
  // freshly allocated array from a zustand selector breaks snapshot caching.
  const threadMessages = useMessagesStore(state => state.threads[threadId]) ?? EMPTY_MESSAGES;
  const filters = useMessagesStore(state => state.filters);
  const unread = useMessagesStore(state => state.unread[threadId] ?? 0);
  const draft = useMessagesStore(state => state.drafts[threadId] ?? '');

  const messages = useMemo(
    () => filterMessages(threadMessages, filters),
    [threadMessages, filters],
  );
  const logMessages = useMemo(() => toLogMessages(messages), [messages]);

  const sendRaw = useMutation<Message, Error, SendMessageInput>({
    mutationFn: input => messagesApi.send(input),
    onSuccess: message => {
      appendMessage(message);
      queryClient.invalidateQueries({ queryKey: messageKeys.thread(threadId) });
    },
  });

  const send = useMutation<Message, Error, string>({
    mutationFn: content =>
      messagesApi.send({
        sender_id: senderId,
        receiver_id: receiverId,
        session_id: threadId === BROADCAST_THREAD ? undefined : threadId,
        message_type: 'task',
        priority: 'normal',
        content,
      }),
    onSuccess: message => {
      appendMessage(message);
      setDraftInStore(threadId, '');
      queryClient.invalidateQueries({ queryKey: messageKeys.thread(threadId) });
    },
  });

  const setDraft = useCallback(
    (value: string) => setDraftInStore(threadId, value),
    [setDraftInStore, threadId],
  );

  const setSearch = useCallback((value: string) => setFilters({ search: value }), [setFilters]);

  return {
    messages,
    logMessages,
    sessions: sessionsQuery.data?.sessions ?? [],
    threadId,
    unread,
    draft,
    isLoading: threadQuery.isLoading,
    error: threadQuery.error,
    setThreadId: setActiveThread,
    setDraft,
    setSearch,
    refetch: () => {
      void threadQuery.refetch();
      void sessionsQuery.refetch();
    },
    send,
    sendRaw,
  };
}

export default useMessages;
