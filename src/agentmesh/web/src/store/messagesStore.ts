/**
 * Cross-session message threads.
 *
 * Messages arrive both from REST (history) and the WebSocket (live), so the
 * store deduplicates on `message_id` and keeps every thread sorted by
 * `created_at`.
 */

import { create } from 'zustand';
import type { Message, MessageType } from '../utils/types';

/** Threads are keyed by session id; broadcasts land in this pseudo-thread. */
export const BROADCAST_THREAD = '__broadcast__';

export interface MessagesFilters {
  search: string;
  type: MessageType | 'all';
}

interface MessagesStore {
  /** `threadId` → ordered messages. */
  threads: Record<string, Message[]>;
  /** Ids already stored, used for O(1) dedupe. */
  seen: Record<string, true>;
  activeThreadId: string | null;
  /** Unread counters per thread, cleared when a thread becomes active. */
  unread: Record<string, number>;
  drafts: Record<string, string>;
  filters: MessagesFilters;

  setThread: (threadId: string, messages: Message[]) => void;
  appendMessage: (message: Message) => void;
  appendMany: (messages: Message[]) => void;
  clearThread: (threadId: string) => void;

  setActiveThread: (threadId: string | null) => void;
  markRead: (threadId: string) => void;
  setDraft: (threadId: string, value: string) => void;
  setFilters: (patch: Partial<MessagesFilters>) => void;
  reset: () => void;
}

const initialFilters: MessagesFilters = { search: '', type: 'all' };

function threadIdOf(message: Message): string {
  return message.session_id ?? message.workflow_id ?? BROADCAST_THREAD;
}

function sortByCreatedAt(messages: Message[]): Message[] {
  return [...messages].sort(
    (a, b) => new Date(a.created_at).getTime() - new Date(b.created_at).getTime(),
  );
}

export const useMessagesStore = create<MessagesStore>((set, get) => ({
  threads: {},
  seen: {},
  activeThreadId: null,
  unread: {},
  drafts: {},
  filters: initialFilters,

  setThread: (threadId, messages) =>
    set(state => {
      const sorted = sortByCreatedAt(messages);
      const seen = { ...state.seen };
      for (const message of sorted) seen[message.message_id] = true;
      return {
        threads: { ...state.threads, [threadId]: sorted },
        seen,
        unread: { ...state.unread, [threadId]: 0 },
      };
    }),

  appendMessage: message => get().appendMany([message]),

  appendMany: messages =>
    set(state => {
      const fresh = messages.filter(message => !state.seen[message.message_id]);
      if (fresh.length === 0) return state;

      const threads = { ...state.threads };
      const unread = { ...state.unread };
      const seen = { ...state.seen };

      for (const message of fresh) {
        const threadId = threadIdOf(message);
        threads[threadId] = sortByCreatedAt([...(threads[threadId] ?? []), message]);
        seen[message.message_id] = true;
        if (threadId !== state.activeThreadId) {
          unread[threadId] = (unread[threadId] ?? 0) + 1;
        }
      }

      return { threads, unread, seen };
    }),

  clearThread: threadId =>
    set(state => {
      const threads = { ...state.threads };
      const removed = threads[threadId] ?? [];
      delete threads[threadId];

      const seen = { ...state.seen };
      for (const message of removed) delete seen[message.message_id];

      const unread = { ...state.unread };
      delete unread[threadId];

      return { threads, seen, unread };
    }),

  setActiveThread: threadId =>
    set(state => ({
      activeThreadId: threadId,
      unread: threadId ? { ...state.unread, [threadId]: 0 } : state.unread,
    })),

  markRead: threadId => set(state => ({ unread: { ...state.unread, [threadId]: 0 } })),

  setDraft: (threadId, value) =>
    set(state => ({ drafts: { ...state.drafts, [threadId]: value } })),

  setFilters: patch => set(state => ({ filters: { ...state.filters, ...patch } })),

  reset: () =>
    set({
      threads: {},
      seen: {},
      activeThreadId: null,
      unread: {},
      drafts: {},
      filters: initialFilters,
    }),
}));

/* ------------------------------------------------------------------ */
/* Selectors                                                           */
/* ------------------------------------------------------------------ */

/** Shared empty array so hook selectors keep a stable snapshot identity. */
export const EMPTY_MESSAGES: Message[] = [];

/**
 * Stable selector — safe to pass straight to `useMessagesStore(...)`.
 * Returns the same array reference until the thread actually changes.
 */
export function selectThread(state: MessagesStore, threadId: string | null): Message[] {
  if (!threadId) return EMPTY_MESSAGES;
  return state.threads[threadId] ?? EMPTY_MESSAGES;
}

/**
 * Pure filter helper.
 *
 * Kept out of the store selectors on purpose: it allocates a new array on
 * every call, which would break `useSyncExternalStore`'s snapshot caching if
 * used directly as a zustand selector. Call it inside `useMemo` instead.
 */
export function filterMessages(messages: Message[], filters: MessagesFilters): Message[] {
  const { search, type } = filters;
  const needle = search.trim().toLowerCase();
  if (type === 'all' && !needle) return messages;

  return messages.filter(message => {
    if (type !== 'all' && message.message_type !== type) return false;
    if (!needle) return true;
    const content =
      typeof message.content === 'string' ? message.content : JSON.stringify(message.content);
    return (
      content.toLowerCase().includes(needle) ||
      message.sender_id.toLowerCase().includes(needle)
    );
  });
}

/** Non-reactive convenience wrapper for `getState()` call sites. */
export function selectFilteredThread(state: MessagesStore, threadId: string | null): Message[] {
  return filterMessages(selectThread(state, threadId), state.filters);
}

export function selectThreadIds(state: MessagesStore): string[] {
  return Object.keys(state.threads);
}

export function selectTotalUnread(state: MessagesStore): number {
  return Object.values(state.unread).reduce((sum, count) => sum + count, 0);
}

export default useMessagesStore;
