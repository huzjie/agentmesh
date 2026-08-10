/**
 * WebSocket hook + context provider.
 *
 * The provider is built with `createElement` so this module can stay a plain
 * `.ts` file alongside the other hooks.
 */

import {
  createContext,
  createElement,
  useCallback,
  useContext,
  useEffect,
  useMemo,
  useRef,
  useState,
} from 'react';
import type { ReactNode } from 'react';
import { WebSocketClient, wsClient } from '../services/ws';
import type { WsConnectionState, WsEnvelope, WsListener } from '../services/ws';

export interface UseWebSocketResult {
  state: WsConnectionState;
  connected: boolean;
  latency: number;
  lastEvent: WsEnvelope | null;
  /** Send an event; returns false when it was queued for later delivery. */
  send: (type: string, payload?: unknown) => boolean;
  /** Subscribe to an event type (`'*'` for everything). Returns unsubscribe. */
  subscribe: <T = unknown>(type: string, listener: WsListener<T>) => () => void;
  reconnect: () => void;
  disconnect: () => void;
  client: WebSocketClient;
}

export interface UseWebSocketOptions {
  /** Connect on mount. Defaults to true. */
  autoConnect?: boolean;
  /** Use a dedicated client instead of the shared singleton. */
  client?: WebSocketClient;
}

/**
 * Subscribe a component to the WebSocket connection.
 * Multiple components may call this — they share the same underlying socket.
 */
export function useWebSocket(options: UseWebSocketOptions = {}): UseWebSocketResult {
  const { autoConnect = true, client = wsClient } = options;

  const [state, setState] = useState<WsConnectionState>(() => client.getState());
  const [latency, setLatency] = useState(() => client.latency);
  const [lastEvent, setLastEvent] = useState<WsEnvelope | null>(() => client.lastEvent);

  useEffect(() => {
    const offState = client.onStateChange(setState);
    const offEvent = client.subscribe('*', envelope => {
      setLastEvent(envelope);
      if (envelope.type === 'pong') setLatency(client.latency);
    });

    if (autoConnect) client.connect();

    return () => {
      offState();
      offEvent();
      // The socket itself is intentionally left open: it is shared between
      // every consumer and torn down by the provider on unmount.
    };
  }, [client, autoConnect]);

  const send = useCallback(
    (type: string, payload: unknown = {}) => client.send(type, payload),
    [client],
  );

  const subscribe = useCallback(
    <T,>(type: string, listener: WsListener<T>) => client.subscribe<T>(type, listener),
    [client],
  );

  const reconnect = useCallback(() => client.reconnect(), [client]);
  const disconnect = useCallback(() => client.disconnect(), [client]);

  return useMemo(
    () => ({
      state,
      connected: state === 'connected',
      latency,
      lastEvent,
      send,
      subscribe,
      reconnect,
      disconnect,
      client,
    }),
    [state, latency, lastEvent, send, subscribe, reconnect, disconnect, client],
  );
}

/**
 * Convenience hook: run `handler` whenever an event of `type` arrives.
 * The handler is kept in a ref so callers do not need to memoise it.
 */
export function useWebSocketEvent<T = unknown>(
  type: string,
  handler: (payload: T, envelope: WsEnvelope<T>) => void,
  client: WebSocketClient = wsClient,
): void {
  const handlerRef = useRef(handler);
  handlerRef.current = handler;

  useEffect(() => {
    return client.subscribe<T>(type, envelope => {
      handlerRef.current(envelope.payload, envelope);
    });
  }, [type, client]);
}

/* ------------------------------------------------------------------ */
/* Context provider                                                    */
/* ------------------------------------------------------------------ */

const WebSocketContext = createContext<UseWebSocketResult | null>(null);

export interface WebSocketProviderProps {
  children: ReactNode;
  client?: WebSocketClient;
  autoConnect?: boolean;
}

export function WebSocketProvider({
  children,
  client = wsClient,
  autoConnect = true,
}: WebSocketProviderProps) {
  const value = useWebSocket({ client, autoConnect });

  // The provider owns the socket lifetime.
  useEffect(() => {
    return () => client.disconnect();
  }, [client]);

  return createElement(WebSocketContext.Provider, { value }, children);
}

/** Access the shared connection. Falls back to the singleton outside a provider. */
export function useWebSocketContext(): UseWebSocketResult {
  const context = useContext(WebSocketContext);
  const fallback = useWebSocket({ autoConnect: context === null });
  return context ?? fallback;
}

export default useWebSocket;
