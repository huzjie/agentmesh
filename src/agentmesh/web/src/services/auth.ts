/**
 * Authentication: login/logout plus token persistence.
 *
 * Deliberately dependency-free (uses `fetch` directly instead of
 * `services/api`) so `services/api` can import `getToken()` without
 * creating an import cycle.
 */

import {
  API_BASE,
  EXPIRY_STORAGE_KEY,
  TOKEN_STORAGE_KEY,
  USER_STORAGE_KEY,
} from '../utils/constants';
import type { AuthSession, AuthUser, LoginInput, LoginResponse } from '../utils/types';

type AuthListener = (session: AuthSession | null) => void;

const listeners = new Set<AuthListener>();

function safeStorage(): Storage | null {
  try {
    return window.localStorage;
  } catch {
    return null;
  }
}

function emit(): void {
  const session = getSession();
  listeners.forEach(listener => listener(session));
}

/* ------------------------------------------------------------------ */
/* Token storage                                                       */
/* ------------------------------------------------------------------ */

export function getToken(): string | null {
  const store = safeStorage();
  if (!store) return null;

  const token = store.getItem(TOKEN_STORAGE_KEY);
  if (!token) return null;

  const rawExpiry = store.getItem(EXPIRY_STORAGE_KEY);
  if (rawExpiry) {
    const expiresAt = Number(rawExpiry);
    if (Number.isFinite(expiresAt) && expiresAt > 0 && Date.now() >= expiresAt) {
      clearSession();
      return null;
    }
  }
  return token;
}

export function getUser(): AuthUser | null {
  const store = safeStorage();
  const raw = store?.getItem(USER_STORAGE_KEY);
  if (!raw) return null;
  try {
    return JSON.parse(raw) as AuthUser;
  } catch {
    return null;
  }
}

export function getSession(): AuthSession | null {
  const token = getToken();
  if (!token) return null;
  const rawExpiry = safeStorage()?.getItem(EXPIRY_STORAGE_KEY);
  const expiresAt = rawExpiry ? Number(rawExpiry) : null;
  return {
    token,
    user: getUser(),
    expiresAt: Number.isFinite(expiresAt) && expiresAt ? expiresAt : null,
  };
}

export function isAuthenticated(): boolean {
  return getToken() !== null;
}

export function setSession(response: LoginResponse): AuthSession {
  const store = safeStorage();
  const expiresAt = response.expires_in ? Date.now() + response.expires_in * 1000 : null;

  if (store) {
    store.setItem(TOKEN_STORAGE_KEY, response.access_token);
    if (response.user) store.setItem(USER_STORAGE_KEY, JSON.stringify(response.user));
    else store.removeItem(USER_STORAGE_KEY);
    if (expiresAt) store.setItem(EXPIRY_STORAGE_KEY, String(expiresAt));
    else store.removeItem(EXPIRY_STORAGE_KEY);
  }

  emit();
  return { token: response.access_token, user: response.user ?? null, expiresAt };
}

export function clearSession(): void {
  const store = safeStorage();
  if (store) {
    store.removeItem(TOKEN_STORAGE_KEY);
    store.removeItem(USER_STORAGE_KEY);
    store.removeItem(EXPIRY_STORAGE_KEY);
  }
  emit();
}

/** Subscribe to session changes. Returns an unsubscribe function. */
export function onAuthChange(listener: AuthListener): () => void {
  listeners.add(listener);
  return () => {
    listeners.delete(listener);
  };
}

/** `Authorization` header for the current token, or an empty object. */
export function authHeader(): Record<string, string> {
  const token = getToken();
  return token ? { Authorization: `Bearer ${token}` } : {};
}

/* ------------------------------------------------------------------ */
/* Network                                                             */
/* ------------------------------------------------------------------ */

export class AuthError extends Error {
  readonly status: number;

  constructor(message: string, status: number) {
    super(message);
    this.name = 'AuthError';
    this.status = status;
  }
}

export async function login(input: LoginInput): Promise<AuthSession> {
  const res = await fetch(`${API_BASE}/auth/login`, {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify(input),
  });

  if (!res.ok) {
    const detail = await res.text().catch(() => '');
    throw new AuthError(detail || `Login failed (${res.status})`, res.status);
  }

  const data = (await res.json()) as LoginResponse;
  if (!data.access_token) {
    throw new AuthError('Login response did not contain an access token', res.status);
  }
  return setSession(data);
}

export async function logout(): Promise<void> {
  const token = getToken();
  if (token) {
    // Best effort: the local session is cleared regardless of the outcome.
    await fetch(`${API_BASE}/auth/logout`, {
      method: 'POST',
      headers: { Authorization: `Bearer ${token}` },
    }).catch(() => undefined);
  }
  clearSession();
}

/** Re-read the profile for the current token. */
export async function fetchCurrentUser(): Promise<AuthUser | null> {
  const token = getToken();
  if (!token) return null;

  const res = await fetch(`${API_BASE}/auth/me`, {
    headers: { Authorization: `Bearer ${token}` },
  });

  if (res.status === 401) {
    clearSession();
    return null;
  }
  if (!res.ok) {
    throw new AuthError(`Failed to load profile (${res.status})`, res.status);
  }

  const user = (await res.json()) as AuthUser;
  safeStorage()?.setItem(USER_STORAGE_KEY, JSON.stringify(user));
  emit();
  return user;
}

export const auth = {
  login,
  logout,
  getToken,
  getUser,
  getSession,
  setSession,
  clearSession,
  isAuthenticated,
  authHeader,
  onAuthChange,
  fetchCurrentUser,
};

export default auth;
