/**
 * WebSocket client with auto-reconnect, topic subscriptions,
 * heartbeat/latency tracking and an outbound queue for messages that are
 * sent while the socket is still connecting.
 */

import { WS_PATH } from '../utils/constants';
import { getToken } from './auth';

export type WsConnectionState = 'connecting' | 'connected' | 'disconnected' | 'reconnecting';

export interface WsEnvelope<T = unknown> {
  /** Event name, e.g. `agent.status`, `workflow.step`, `message.created`. */
  type: string;
  payload: T;
  timestamp?: string;
  id?: string;
}

export type WsListener<T = unknown> = (event: WsEnvelope<T>) => void;
export type WsStateListener = (state: WsConnectionState) => void;

export interface WebSocketClientOptions {
  /** Path or absolute URL. Defaults to `/ws`. */
  path?: string;
  /** Base delay for the exponential backoff, ms. */
  reconnectDelay?: number;
  /** Upper bound for the backoff, ms. */
  maxReconnectDelay?: number;
  /** Give up after N attempts. `0` = retry forever. */
  maxRetries?: number;
  /** Ping interval used for latency measurement, ms. `0` disables it. */
  heartbeatInterval?: number;
}

/** Resolve a ws:// or wss:// URL from a path, honouring the page protocol. */
export function resolveWsUrl(path: string = WS_PATH): string {
  if (path.startsWith('ws://') || path.startsWith('wss://')) return path;

  const protocol = window.location.protocol === 'https:' ? 'wss:' : 'ws:';
  const normalised = path.startsWith('/') ? path : `/${path}`;
  const url = `${protocol}//${window.location.host}${normalised}`;

  const token = getToken();
  return token ? `${url}?token=${encodeURIComponent(token)}` : url;
}

const WILDCARD = '*';

export class WebSocketClient {
  private socket: WebSocket | null = null;
  private state: WsConnectionState = 'disconnected';
  private attempts = 0;
  private closedByUser = false;
  private outbox: string[] = [];
  private reconnectTimer: number | null = null;
  private heartbeatTimer: number | null = null;
  private lastPingAt = 0;

  private readonly topicListeners = new Map<string, Set<WsListener>>();
  private readonly stateListeners = new Set<WsStateListener>();

  private readonly path: string;
  private readonly reconnectDelay: number;
  private readonly maxReconnectDelay: number;
  private readonly maxRetries: number;
  private readonly heartbeatInterval: number;

  /** Round-trip time of the last heartbeat, in ms. */
  latency = 0;
  /** Last envelope received, useful for debug panels. */
  lastEvent: WsEnvelope | null = null;

  constructor(options: WebSocketClientOptions = {}) {
    this.path = options.path ?? WS_PATH;
    this.reconnectDelay = options.reconnectDelay ?? 1000;
    this.maxReconnectDelay = options.maxReconnectDelay ?? 30_000;
    this.maxRetries = options.maxRetries ?? 0;
    this.heartbeatInterval = options.heartbeatInterval ?? 25_000;
  }

  /* ---------------------------------------------------------------- */
  /* Lifecycle                                                        */
  /* ---------------------------------------------------------------- */

  connect(): void {
    if (this.socket && (this.socket.readyState === WebSocket.OPEN || this.socket.readyState === WebSocket.CONNECTING)) {
      return;
    }

    this.closedByUser = false;
    this.setState(this.attempts === 0 ? 'connecting' : 'reconnecting');

    try {
      this.socket = new WebSocket(resolveWsUrl(this.path));
    } catch {
      this.scheduleReconnect();
      return;
    }

    this.socket.onopen = () => {
      this.attempts = 0;
      this.setState('connected');
      this.flushOutbox();
      this.startHeartbeat();
    };

    this.socket.onmessage = event => this.handleMessage(event);

    this.socket.onerror = () => {
      // `onclose` always follows `onerror`; reconnect handling lives there.
      this.emit({ type: 'ws.error', payload: { message: 'WebSocket error' } });
    };

    this.socket.onclose = () => {
      this.stopHeartbeat();
      this.socket = null;
      if (this.closedByUser) {
        this.setState('disconnected');
        return;
      }
      this.scheduleReconnect();
    };
  }

  disconnect(): void {
    this.closedByUser = true;
    this.clearReconnect();
    this.stopHeartbeat();
    this.socket?.close(1000, 'client disconnect');
    this.socket = null;
    this.setState('disconnected');
  }

  /** Force an immediate reconnect (used by the "Reconnect" button). */
  reconnect(): void {
    this.clearReconnect();
    this.attempts = 0;
    this.closedByUser = false;
    this.socket?.close();
    this.socket = null;
    this.connect();
  }

  private scheduleReconnect(): void {
    if (this.maxRetries > 0 && this.attempts >= this.maxRetries) {
      this.setState('disconnected');
      return;
    }

    this.attempts += 1;
    this.setState('reconnecting');

    const delay = Math.min(
      this.reconnectDelay * 2 ** (this.attempts - 1),
      this.maxReconnectDelay,
    );
    // Jitter avoids a thundering herd when the backend restarts.
    const jittered = delay + Math.random() * 300;

    this.clearReconnect();
    this.reconnectTimer = window.setTimeout(() => this.connect(), jittered);
  }

  private clearReconnect(): void {
    if (this.reconnectTimer !== null) {
      window.clearTimeout(this.reconnectTimer);
      this.reconnectTimer = null;
    }
  }

  /* ---------------------------------------------------------------- */
  /* Heartbeat                                                        */
  /* ---------------------------------------------------------------- */

  private startHeartbeat(): void {
    if (this.heartbeatInterval <= 0) return;
    this.stopHeartbeat();
    this.heartbeatTimer = window.setInterval(() => {
      this.lastPingAt = Date.now();
      this.send('ping', { at: this.lastPingAt });
    }, this.heartbeatInterval);
  }

  private stopHeartbeat(): void {
    if (this.heartbeatTimer !== null) {
      window.clearInterval(this.heartbeatTimer);
      this.heartbeatTimer = null;
    }
  }

  /* ---------------------------------------------------------------- */
  /* Messaging                                                        */
  /* ---------------------------------------------------------------- */

  private handleMessage(event: MessageEvent<string>): void {
    let envelope: WsEnvelope;

    try {
      const parsed = JSON.parse(event.data) as Partial<WsEnvelope> & Record<string, unknown>;
      envelope = {
        type: typeof parsed.type === 'string' ? parsed.type : 'message',
        payload: 'payload' in parsed ? parsed.payload : parsed,
        timestamp: typeof parsed.timestamp === 'string' ? parsed.timestamp : new Date().toISOString(),
        id: typeof parsed.id === 'string' ? parsed.id : undefined,
      };
    } catch {
      envelope = {
        type: 'message',
        payload: event.data,
        timestamp: new Date().toISOString(),
      };
    }

    if (envelope.type === 'pong' && this.lastPingAt) {
      this.latency = Date.now() - this.lastPingAt;
    }

    this.lastEvent = envelope;
    this.emit(envelope);
  }

  /** Send an event. Returns `false` when the payload was queued instead. */
  send(type: string, payload: unknown = {}): boolean {
    const data = JSON.stringify({ type, payload, timestamp: new Date().toISOString() });

    if (this.socket?.readyState === WebSocket.OPEN) {
      this.socket.send(data);
      return true;
    }

    // Bounded queue — drop the oldest entries rather than grow forever.
    this.outbox.push(data);
    if (this.outbox.length > 100) this.outbox.shift();
    if (!this.socket && !this.closedByUser) this.connect();
    return false;
  }

  private flushOutbox(): void {
    if (this.socket?.readyState !== WebSocket.OPEN) return;
    const pending = this.outbox;
    this.outbox = [];
    for (const data of pending) this.socket.send(data);
  }

  /* ---------------------------------------------------------------- */
  /* Subscriptions                                                    */
  /* ---------------------------------------------------------------- */

  /**
   * Subscribe to an event type. Pass `'*'` to receive every event.
   * Returns an unsubscribe function.
   */
  subscribe<T = unknown>(type: string, listener: WsListener<T>): () => void {
    const set = this.topicListeners.get(type) ?? new Set<WsListener>();
    set.add(listener as WsListener);
    this.topicListeners.set(type, set);

    return () => {
      const current = this.topicListeners.get(type);
      if (!current) return;
      current.delete(listener as WsListener);
      if (current.size === 0) this.topicListeners.delete(type);
    };
  }

  onStateChange(listener: WsStateListener): () => void {
    this.stateListeners.add(listener);
    listener(this.state);
    return () => {
      this.stateListeners.delete(listener);
    };
  }

  private emit(envelope: WsEnvelope): void {
    this.topicListeners.get(envelope.type)?.forEach(listener => listener(envelope));
    this.topicListeners.get(WILDCARD)?.forEach(listener => listener(envelope));
  }

  private setState(state: WsConnectionState): void {
    if (this.state === state) return;
    this.state = state;
    this.stateListeners.forEach(listener => listener(state));
  }

  /* ---------------------------------------------------------------- */
  /* Introspection                                                    */
  /* ---------------------------------------------------------------- */

  getState(): WsConnectionState {
    return this.state;
  }

  isConnected(): boolean {
    return this.state === 'connected';
  }
}

/** Shared singleton used by the WebSocket provider. */
export const wsClient = new WebSocketClient();

export default wsClient;
