/**
 * Supabase Auth client - TypeScript port of js/auth.js
 */

interface AuthConfig {
  supabaseUrl: string;
  supabaseAnonKey: string;
}

interface AuthSession {
  accessToken: string;
  refreshToken: string;
  expiresAt: number;
  userId: string | null;
  email: string | null;
}

interface TokenResponse {
  access_token: string;
  refresh_token: string;
  expires_in: number;
  user?: {
    id: string;
    email: string;
  };
}

const TOKEN_KEY = 'anki.auth.session';
const REFRESH_MARGIN_MS = 60 * 1000;

let configPromise: Promise<AuthConfig> | null = null;
let refreshPromise: Promise<string> | null = null;
let onSessionLost: (() => void) | null = null;

function storage(): Storage | null {
  try {
    return typeof localStorage === 'undefined' ? null : localStorage;
  } catch {
    return null;
  }
}

export function getSession(): AuthSession | null {
  const store = storage();
  if (!store) return null;
  try {
    const parsed = JSON.parse(store.getItem(TOKEN_KEY) || 'null');
    return parsed && parsed.accessToken ? parsed : null;
  } catch {
    return null;
  }
}

export function saveSession(session: AuthSession | null): void {
  const store = storage();
  if (!store) return;
  try {
    if (session) store.setItem(TOKEN_KEY, JSON.stringify(session));
    else store.removeItem(TOKEN_KEY);
  } catch {
    /* private browsing - session lives until reload */
  }
}

export function setSessionLostHandler(handler: (() => void) | null): void {
  onSessionLost = typeof handler === 'function' ? handler : null;
}

function getConfig(): Promise<AuthConfig> {
  if (!configPromise) {
    const configUrl = typeof window !== 'undefined' && typeof window.getApiUrl === 'function'
      ? window.getApiUrl('/api/config')
      : '/api/config';
    configPromise = fetch(configUrl, { headers: { Accept: 'application/json' } })
      .then((response) => {
        if (!response.ok) throw new Error('Не вдалося отримати конфігурацію');
        return response.json() as Promise<AuthConfig>;
      })
      .catch((error) => {
        configPromise = null;
        throw error;
      });
  }
  return configPromise;
}

async function authRequest(path: string, body: Record<string, unknown>, token?: string): Promise<any> {
  const config = await getConfig();
  if (!config.supabaseUrl || !config.supabaseAnonKey) {
    throw new Error('Сервер не налаштований на вхід у Supabase');
  }
  const headers: Record<string, string> = {
    'Content-Type': 'application/json',
    apikey: config.supabaseAnonKey
  };
  if (token) headers.Authorization = `Bearer ${token}`;

  const response = await fetch(`${config.supabaseUrl}/auth/v1${path}`, {
    method: 'POST',
    headers,
    body: JSON.stringify(body)
  });
  const data = await response.json().catch(() => ({}));
  if (!response.ok) {
    throw new Error(
      data.error_description || data.msg || data.message || 'Не вдалося увійти'
    );
  }
  return data;
}

function toSession(data: TokenResponse): AuthSession {
  return {
    accessToken: data.access_token,
    refreshToken: data.refresh_token,
    expiresAt: Date.now() + (Number(data.expires_in) || 3600) * 1000,
    userId: data.user ? data.user.id : null,
    email: data.user ? data.user.email : null
  };
}

export async function signIn(email: string, password: string): Promise<AuthSession> {
  const data = await authRequest('/token?grant_type=password', { email, password });
  const session = toSession(data);
  saveSession(session);
  return session;
}

export function signOut(): void {
  saveSession(null);
}

// Повертає діючий access-токен, оновлюючи його за потреби.
export async function getAccessToken(): Promise<string | null> {
  const session = getSession();
  if (!session) return null;

  if (Date.now() < session.expiresAt - REFRESH_MARGIN_MS) {
    return session.accessToken;
  }
  if (!session.refreshToken) {
    signOut();
    if (onSessionLost) onSessionLost();
    return null;
  }

  if (!refreshPromise) {
    refreshPromise = authRequest(
      '/token?grant_type=refresh_token',
      { refresh_token: session.refreshToken }
    )
      .then((data) => {
        const next = toSession(data);
        saveSession(next);
        return next.accessToken;
      })
      .catch((error) => {
        saveSession(null);
        if (onSessionLost) onSessionLost();
        throw error;
      })
      .finally(() => {
        refreshPromise = null;
      });
  }

  return refreshPromise;
}

export async function signOutRemotely(): Promise<void> {
  const session = getSession();
  saveSession(null);
  if (!session || !session.accessToken) return;
  await authRequest('/logout', {}, session.accessToken).catch(() => {
    /* локально вже вийшли — відповідь сервера не важлива */
  });
}

export const auth = {
  getSession,
  getConfig,
  signIn,
  signOut,
  signOutRemotely,
  getAccessToken,
  setSessionLostHandler
};

// For backward compatibility with existing HTML scripts
if (typeof window !== 'undefined') {
  (window as any).AnkiAuth = auth;
}