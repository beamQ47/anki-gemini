import type {
  BrainMode,
  CardStyle,
  CardTemplate,
  DeckNode,
  DeckOperation,
  DeckProposal,
  Flashcard,
  ModelChainEntry,
  ModelQuotaStatus,
  ProcessEvent,
  StyleProposal,
} from '../demo/types';
import {
  buildCardTemplates,
  describeStyleCss,
  isFieldEmpty,
  normalizeMathDelimiters,
  resolveFieldNames,
} from './anki';

export const SESSION_STORAGE_KEY = 'anki.auth.session';
const STYLE_META_KEY = 'anki.style.meta.v1';
const REFRESH_MARGIN_MS = 60_000;

export interface AuthSession {
  accessToken: string;
  refreshToken: string;
  expiresAt: number;
  userId: string | null;
  email: string | null;
  displayName?: string | null;
}

export interface SignUpResult {
  session: AuthSession | null;
  needsConfirmation: boolean;
  alreadyRegistered?: boolean;
}

export type AuthCallbackResult =
  | { kind: 'none' }
  | { kind: 'session'; session: AuthSession; type: string }
  | { kind: 'recovery'; session: AuthSession }
  | { kind: 'error'; message: string };

export class AuthApiError extends Error {
  code?: string;

  constructor(message: string, code?: string) {
    super(message);
    this.name = 'AuthApiError';
    this.code = code;
  }
}

export class ApiError extends Error {
  status: number;
  code?: string;
  details?: Record<string, unknown>;

  constructor(
    message: string,
    status: number,
    code?: string,
    details?: Record<string, unknown>
  ) {
    super(message);
    this.name = 'ApiError';
    this.status = status;
    this.code = code;
    this.details = details;
  }
}

import { getCurrentLang, localizeBackendMessage, localizeQuotaHint, translate, type Language } from './i18n';

export function isEmailNotConfirmedError(err: unknown): boolean {
  if (!err) return false;
  if (err instanceof AuthApiError && err.code === 'email_not_confirmed') return true;
  const msg = err instanceof Error ? err.message.toLowerCase() : String(err).toLowerCase();
  return (
    msg.includes('не підтверджено') ||
    msg.includes('email not confirmed') ||
    msg.includes('not confirmed yet')
  );
}

export function translateAuthError(
  rawMessage: string,
  errorCode?: string,
  lang: Language = getCurrentLang()
): string {
  const code = (errorCode || '').trim().toLowerCase();
  const msg = (rawMessage || '').trim();
  const lower = msg.toLowerCase();

  if (code === 'invalid_credentials' || lower.includes('invalid login credentials')) {
    return translate('auth.err.invalidCredentials', undefined, lang);
  }
  if (code === 'email_not_confirmed' || lower.includes('email not confirmed')) {
    return translate('auth.err.emailNotConfirmed', undefined, lang);
  }
  if (
    code === 'user_already_exists' ||
    code === 'email_exists' ||
    lower.includes('user already registered') ||
    lower.includes('already been registered')
  ) {
    return translate('auth.err.userExists', undefined, lang);
  }
  if (code === 'weak_password' || lower.includes('password should be at least')) {
    return translate('auth.err.weakPassword', undefined, lang);
  }
  if (
    code === 'over_email_send_rate_limit' ||
    code === 'over_request_rate_limit' ||
    lower.includes('rate limit') ||
    lower.includes('too many requests') ||
    lower.includes('for security purposes, you can only request this after')
  ) {
    return translate('auth.err.rateLimit', undefined, lang);
  }
  if (code === 'email_address_invalid' || lower.includes('unable to validate email')) {
    return translate('auth.err.emailFormat', undefined, lang);
  }
  if (code === 'signup_disabled' || lower.includes('signups not allowed')) {
    return translate('auth.err.signupDisabled', undefined, lang);
  }
  if (
    code === 'otp_expired' ||
    code === 'access_denied' ||
    lower.includes('invalid or has expired') ||
    lower.includes('token has expired')
  ) {
    return translate('auth.err.otpExpired', undefined, lang);
  }
  if (code === 'same_password' || lower.includes('new password should be different')) {
    return translate('auth.err.samePassword', undefined, lang);
  }

  return msg || translate('auth.err.generic', undefined, lang);
}

export interface PublicConfig {
  supabaseUrl: string;
  supabaseAnonKey: string;
  authRequired: boolean;
}

export interface BackendNote {
  id: string;
  values: Record<string, string>;
  createdAt?: number;
}

export interface BackendDeck {
  id: string;
  parentId: string | null;
  styleId: string | null;
  title: string;
  fieldNames: string[];
  css: string;
  templates: Record<string, unknown>[];
  styles?: Record<string, unknown>;
  updatedAt?: number;
  createdAt?: number;
  cards: BackendNote[];
}

export interface BackendStyle {
  id: string;
  name: string;
  css: string;
  frontHtml?: string;
  backHtml?: string;
  createdAt?: number;
  updatedAt?: number;
}

export interface BackendModelStatus {
  name: string;
  state: 'ready' | 'active' | 'skipped' | 'failed' | 'success';
  reason?: string | null;
  latency_ms?: number | null;
  elapsed_ms?: number;
}

export interface BackendJobSummary {
  job_id: string;
  chat_id: string;
  brain_mode: BrainMode;
  prompt_preview: string;
  status: 'running' | 'completed' | 'failed' | 'cancelled';
  started_at: number;
  finished_at?: number | null;
  elapsed_ms: number;
  active_model: string;
  live_thoughts: string;
  thoughts: string;
  error?: string | null;
  result?: ChatApiResponse | null;
}

export type AiProviderName = 'gemini' | 'groq' | 'openrouter';

export interface ProviderAvailability {
  gemini: boolean;
  groq: boolean;
  openrouter: boolean;
}

export interface AvailableModelSpec {
  id: string;
  name: string;
  provider: AiProviderName;
  api_model: string;
  tier: 'smart' | 'fast';
  supports_vision: boolean;
  supports_pdf: boolean;
  context_length?: number | null;
  max_output_tokens: number;
  quota_hint: string;
  is_free: boolean;
  configured: boolean;
  quota_status?: ModelQuotaStatus | null;
}

export interface AvailableModelsResponse {
  models: AvailableModelSpec[];
  providers: ProviderAvailability;
}

export interface UserModelConfig {
  name: string;
  enabled: boolean;
  provider?: AiProviderName;
  tier?: 'smart' | 'fast';
  quota_hint?: string;
  supports_vision?: boolean;
  supports_pdf?: boolean;
  configured?: boolean;
  quota_status?: ModelQuotaStatus | null;
}

export interface ModeChainInfo {
  models: UserModelConfig[];
  is_custom: boolean;
  default_chain: string[];
}

export interface ModelChainConfigResponse {
  mode?: BrainMode;
  models: UserModelConfig[];
  is_custom: boolean;
  default_chain: string[];
  modes?: Record<BrainMode, ModeChainInfo>;
  providers?: ProviderAvailability;
}

export interface BackendProcessStatus {
  status: string;
  brain_mode?: BrainMode;
  active_model: string;
  model_chain: string[];
  model_statuses?: Array<
    BackendModelStatus & {
      provider?: AiProviderName;
      tier?: 'smart' | 'fast';
      quota_hint?: string;
      quota_status?: ModelQuotaStatus | null;
    }
  >;
  is_custom_chain?: boolean;
  user_models?: UserModelConfig[];
  modes?: Record<BrainMode, ModeChainInfo>;
  providers?: ProviderAvailability;
  step_description: string;
  last_model: string;
  last_latency_ms: number;
  is_generating: boolean;
  elapsed_ms?: number;
  active_task: { prompt: string; start_time: number } | null;
  active_job?: BackendJobSummary | null;
  completed_jobs?: BackendJobSummary[];
  events: Array<{
    timestamp?: number;
    time?: string;
    text: string;
    level?: string;
    model?: string | null;
  }>;
}

export interface ChatApiResponse {
  job_id?: string;
  reply: string;
  thoughts?: string;
  model_used?: string;
  cards: Array<Record<string, string>>;
  model?: {
    deck_name?: string;
    field_names?: string[];
    css?: string;
    templates?: Record<string, unknown>[];
  };
  style_proposal?: StyleProposal | null;
  deck_proposal?: DeckProposal | null;
}

let cachedConfig: PublicConfig | null = null;
let refreshInFlight: Promise<string | null> | null = null;
let onSessionLostCb: (() => void) | null = null;

export function setSessionLostHandler(cb: (() => void) | null) {
  onSessionLostCb = cb;
}

export function getStoredSession(): AuthSession | null {
  try {
    const raw = localStorage.getItem(SESSION_STORAGE_KEY);
    if (!raw) return null;
    const parsed = JSON.parse(raw) as Partial<AuthSession>;
    return parsed && parsed.accessToken ? (parsed as AuthSession) : null;
  } catch {
    return null;
  }
}

export function saveSession(session: AuthSession | null) {
  try {
    if (session) {
      localStorage.setItem(SESSION_STORAGE_KEY, JSON.stringify(session));
    } else {
      localStorage.removeItem(SESSION_STORAGE_KEY);
    }
  } catch {
    // ignore storage quota / private mode errors
  }
}

export function resetPublicConfigCacheForTests() {
  cachedConfig = null;
}

export async function getPublicConfig(): Promise<PublicConfig> {
  if (cachedConfig) return cachedConfig;
  const res = await fetch('/api/config', { headers: { Accept: 'application/json' } });
  if (!res.ok) throw new Error(translate('auth.err.configLoad'));
  const data = (await res.json()) as PublicConfig;
  cachedConfig = data;
  return data;
}

function getAuthRedirectTo(): string | undefined {
  if (typeof window === 'undefined' || !window.location?.origin) return undefined;
  return `${window.location.origin}${window.location.pathname || '/'}`;
}

async function supabaseAuthRequest(
  path: string,
  body?: Record<string, unknown>,
  token?: string,
  method: 'GET' | 'POST' | 'PUT' = 'POST'
): Promise<Record<string, unknown>> {
  const config = await getPublicConfig();
  if (!config.supabaseUrl || !config.supabaseAnonKey) {
    throw new AuthApiError(translate('auth.err.supabaseNotConfigured'));
  }
  const headers: Record<string, string> = {
    apikey: config.supabaseAnonKey,
  };
  if (method !== 'GET') {
    headers['Content-Type'] = 'application/json';
  }
  if (token) headers.Authorization = `Bearer ${token}`;

  const res = await fetch(`${config.supabaseUrl}/auth/v1${path}`, {
    method,
    headers,
    body: method === 'GET' ? undefined : JSON.stringify(body ?? {}),
  });
  const data = (await res.json().catch(() => ({}))) as Record<string, unknown>;
  if (!res.ok) {
    const code =
      (typeof data.error_code === 'string' && data.error_code) ||
      (typeof data.code === 'string' && data.code) ||
      (typeof data.error === 'string' && data.error) ||
      undefined;
    const rawMsg =
      (data.error_description as string) ||
      (data.msg as string) ||
      (data.message as string) ||
      translate('auth.err.loginFailed');
    throw new AuthApiError(translateAuthError(rawMsg, code), code);
  }
  return data;
}

function toAuthSession(data: Record<string, unknown>): AuthSession {
  const user = (data.user as { id?: string; email?: string; user_metadata?: Record<string, unknown> } | undefined) ?? undefined;
  const displayName =
    typeof user?.user_metadata?.display_name === 'string'
      ? user.user_metadata.display_name
      : null;
  return {
    accessToken: String(data.access_token || ''),
    refreshToken: String(data.refresh_token || ''),
    expiresAt: Date.now() + (Number(data.expires_in) || 3600) * 1000,
    userId: user?.id ?? null,
    email: user?.email ?? null,
    displayName,
  };
}

export async function signIn(email: string, password: string): Promise<AuthSession> {
  const data = await supabaseAuthRequest('/token?grant_type=password', { email, password });
  const session = toAuthSession(data);
  saveSession(session);
  return session;
}

export async function signUp(
  email: string,
  password: string,
  displayName?: string
): Promise<SignUpResult> {
  const redirectTo = getAuthRedirectTo();
  const path = redirectTo
    ? `/signup?redirect_to=${encodeURIComponent(redirectTo)}`
    : '/signup';
  const trimmedName = displayName?.trim();
  const body: Record<string, unknown> = { email, password };
  if (trimmedName) {
    body.data = { display_name: trimmedName };
  }

  const data = await supabaseAuthRequest(path, body);
  if (data.access_token) {
    const session = toAuthSession(data);
    saveSession(session);
    return { session, needsConfirmation: false };
  }
  if (Array.isArray(data.identities) && data.identities.length === 0) {
    return { session: null, needsConfirmation: false, alreadyRegistered: true };
  }
  return { session: null, needsConfirmation: true };
}

export async function resendConfirmationEmail(email: string): Promise<void> {
  const redirectTo = getAuthRedirectTo();
  const path = redirectTo
    ? `/resend?redirect_to=${encodeURIComponent(redirectTo)}`
    : '/resend';
  await supabaseAuthRequest(path, { type: 'signup', email });
}

export async function requestPasswordReset(email: string): Promise<void> {
  const redirectTo = getAuthRedirectTo();
  const path = redirectTo
    ? `/recover?redirect_to=${encodeURIComponent(redirectTo)}`
    : '/recover';
  await supabaseAuthRequest(path, { email });
}

export async function updateUserAuth(updates: {
  password?: string;
  displayName?: string;
}): Promise<AuthSession> {
  const token = await getAccessToken();
  if (!token) {
    throw new AuthApiError(translate('auth.err.authRequired'));
  }
  const body: Record<string, unknown> = {};
  if (updates.password) {
    body.password = updates.password;
  }
  if (updates.displayName !== undefined) {
    body.data = { display_name: updates.displayName.trim() };
  }

  const userData = await supabaseAuthRequest('/user', body, token, 'PUT');
  const current = getStoredSession();
  const metadata = (userData.user_metadata as Record<string, unknown> | undefined) ?? undefined;
  const nextDisplayName =
    typeof metadata?.display_name === 'string'
      ? metadata.display_name
      : updates.displayName !== undefined
        ? updates.displayName.trim()
        : current?.displayName ?? null;
  const nextSession: AuthSession = {
    accessToken: current?.accessToken || token,
    refreshToken: current?.refreshToken || '',
    expiresAt: current?.expiresAt || Date.now() + 3600 * 1000,
    userId: typeof userData.id === 'string' ? userData.id : current?.userId ?? null,
    email: typeof userData.email === 'string' ? userData.email : current?.email ?? null,
    displayName: nextDisplayName,
  };
  saveSession(nextSession);
  return nextSession;
}

export async function consumeAuthCallbackFromUrl(): Promise<AuthCallbackResult> {
  if (typeof window === 'undefined') return { kind: 'none' };
  const rawHash = window.location.hash || '';
  if (!rawHash || rawHash === '#') return { kind: 'none' };

  const params = new URLSearchParams(rawHash.startsWith('#') ? rawHash.slice(1) : rawHash);
  const accessToken = params.get('access_token');
  const refreshToken = params.get('refresh_token');
  const expiresIn = params.get('expires_in');
  const type = params.get('type') || '';
  const error = params.get('error');
  const errorCode = params.get('error_code');
  const errorDescription = params.get('error_description');

  if (!accessToken && !error && !errorDescription) {
    return { kind: 'none' };
  }

  if (typeof window.history?.replaceState === 'function') {
    const cleanUrl = `${window.location.pathname || '/'}${window.location.search || ''}`;
    window.history.replaceState(null, '', cleanUrl);
  }

  if (error || errorDescription) {
    return {
      kind: 'error',
      message: translateAuthError(errorDescription || error || '', errorCode || undefined),
    };
  }

  if (!accessToken) {
    return { kind: 'error', message: translate('auth.err.callbackFailed') };
  }

  try {
    const userData = await supabaseAuthRequest('/user', undefined, accessToken, 'GET');
    const metadata = (userData.user_metadata as Record<string, unknown> | undefined) ?? undefined;
    const session: AuthSession = {
      accessToken,
      refreshToken: refreshToken || '',
      expiresAt: Date.now() + (Number(expiresIn) || 3600) * 1000,
      userId: typeof userData.id === 'string' ? userData.id : null,
      email: typeof userData.email === 'string' ? userData.email : null,
      displayName: typeof metadata?.display_name === 'string' ? metadata.display_name : null,
    };
    saveSession(session);
    if (type === 'recovery') {
      return { kind: 'recovery', session };
    }
    return { kind: 'session', session, type: type || 'signup' };
  } catch (err) {
    return {
      kind: 'error',
      message: err instanceof Error ? err.message : translate('auth.err.confirmFailed'),
    };
  }
}

export async function getAccessToken(): Promise<string | null> {
  const session = getStoredSession();
  if (!session) return null;

  if (Date.now() < session.expiresAt - REFRESH_MARGIN_MS) {
    return session.accessToken;
  }
  if (!session.refreshToken) {
    saveSession(null);
    onSessionLostCb?.();
    return null;
  }

  if (!refreshInFlight) {
    refreshInFlight = supabaseAuthRequest('/token?grant_type=refresh_token', {
      refresh_token: session.refreshToken,
    })
      .then((data) => {
        const next = toAuthSession(data);
        saveSession(next);
        return next.accessToken;
      })
      .catch(() => {
        saveSession(null);
        onSessionLostCb?.();
        return null;
      })
      .finally(() => {
        refreshInFlight = null;
      });
  }

  return refreshInFlight;
}

export async function signOutRemotely(): Promise<void> {
  const session = getStoredSession();
  saveSession(null);
  if (!session?.accessToken) return;
  try {
    await supabaseAuthRequest('/logout', {}, session.accessToken);
  } catch {
    // ignore remote logout errors
  }
}

export async function apiFetch(
  path: string,
  init: RequestInit = {}
): Promise<Response> {
  const token = await getAccessToken();
  if (!token) {
    throw new Error(translate('auth.err.authRequired'));
  }

  const headers = new Headers(init.headers);
  headers.set('Authorization', `Bearer ${token}`);

  let res = await fetch(path, { ...init, headers });
  if (res.status === 401) {
    const session = getStoredSession();
    if (session) {
      saveSession({ ...session, expiresAt: 0 });
      const refreshed = await getAccessToken();
      if (refreshed) {
        headers.set('Authorization', `Bearer ${refreshed}`);
        res = await fetch(path, { ...init, headers });
      }
    }
  }
  return res;
}

export async function apiJson<T>(path: string, init: RequestInit = {}): Promise<T> {
  const headers = new Headers(init.headers);
  if (init.body && !(init.body instanceof FormData) && !headers.has('Content-Type')) {
    headers.set('Content-Type', 'application/json');
  }
  const res = await apiFetch(path, { ...init, headers });
  if (!res.ok) {
    const errBody = (await res.json().catch(() => ({}))) as {
      detail?: string | { code?: string; message?: string; [key: string]: unknown };
      message?: string;
    };
    if (errBody.detail && typeof errBody.detail === 'object') {
      const rawMsg =
        typeof errBody.detail.message === 'string' && errBody.detail.message
          ? errBody.detail.message
          : translate('auth.err.serverError', { status: res.status });
      throw new ApiError(
        localizeBackendMessage(rawMsg),
        res.status,
        typeof errBody.detail.code === 'string' ? errBody.detail.code : undefined,
        errBody.detail
      );
    }
    const rawMsg =
      (typeof errBody.detail === 'string' ? errBody.detail : '') ||
      errBody.message ||
      translate('auth.err.serverError', { status: res.status });
    throw new ApiError(localizeBackendMessage(rawMsg), res.status);
  }
  return (await res.json()) as T;
}

// --- Style metadata cache (description / accentHex live locally while name & css live in Postgres) ---

interface StyleLocalMeta {
  description?: string;
  accentHex?: string;
  surfacePreview?: CardStyle['surfacePreview'];
}

function readStyleMetaMap(): Record<string, StyleLocalMeta> {
  try {
    return JSON.parse(localStorage.getItem(STYLE_META_KEY) || '{}') as Record<string, StyleLocalMeta>;
  } catch {
    return {};
  }
}

export function saveStyleLocalMeta(id: string, meta: StyleLocalMeta) {
  try {
    const map = readStyleMetaMap();
    map[id] = { ...map[id], ...meta };
    localStorage.setItem(STYLE_META_KEY, JSON.stringify(map));
  } catch {
    // ignore
  }
}

const DEFAULT_ACCENTS = ['#4F7CFF', '#10B981', '#D97757', '#8AB4F8', '#EAB308'];

export function mapBackendStyle(s: BackendStyle, index = 0): CardStyle {
  const meta = readStyleMetaMap()[s.id] ?? {};
  const css = s.css || '';
  return {
    id: s.id,
    name: s.name,
    description: meta.description || describeStyleCss(css),
    accentHex: meta.accentHex || DEFAULT_ACCENTS[index % DEFAULT_ACCENTS.length],
    surfacePreview: meta.surfacePreview || 'editorial',
    cssSnippet: css,
    frontHtml: s.frontHtml || '',
    backHtml: s.backHtml || '',
  };
}

// --- Formatters & Mappers ---

export function formatRelativeTimestamp(ts?: number, lang: Language = getCurrentLang()): string {
  if (!ts) return translate('common.justNow', undefined, lang);
  const d = new Date(ts);
  const now = new Date();
  const sameDay =
    d.getDate() === now.getDate() &&
    d.getMonth() === now.getMonth() &&
    d.getFullYear() === now.getFullYear();
  const locale = lang === 'en' ? 'en-US' : 'uk-UA';
  const time = d.toLocaleTimeString(locale, { hour: '2-digit', minute: '2-digit' });
  if (sameDay) return translate('common.todayAt', { time }, lang);
  return d.toLocaleDateString(locale, { day: '2-digit', month: 'short' });
}

export function noteToFlashcard(
  note: BackendNote,
  fieldNames: string[] = []
): Flashcard {
  const raw = note.values || {};
  const orderedKeys = resolveFieldNames(
    [{ id: note.id, values: raw, fieldNames }],
    fieldNames
  );
  const values: Record<string, string> = {};
  orderedKeys.forEach((key, idx) => {
    let text = raw[key] == null ? '' : normalizeMathDelimiters(String(raw[key]).trim());
    if (idx > 0 && isFieldEmpty(text)) text = '';
    values[key] = text;
  });

  return {
    id: note.id,
    values,
    fieldNames: orderedKeys,
  };
}

export function flashcardToNoteValues(
  card: Flashcard,
  deckFieldNames: string[] = []
): Record<string, string> {
  const orderedKeys = resolveFieldNames([card], deckFieldNames);
  const values: Record<string, string> = {};
  orderedKeys.forEach((key, idx) => {
    let text = card.values?.[key] == null ? '' : normalizeMathDelimiters(String(card.values[key]).trim());
    if (idx > 0 && isFieldEmpty(text)) text = '';
    values[key] = text;
  });
  return values;
}

export function mapBackendDeck(d: BackendDeck): DeckNode {
  const rawCards: Flashcard[] = (d.cards || []).map((n) => ({
    id: n.id,
    values: n.values || {},
    fieldNames: d.fieldNames,
  }));
  const fieldNames = resolveFieldNames(rawCards, d.fieldNames);
  const cards = (d.cards || []).map((n) => noteToFlashcard(n, fieldNames));
  const templates = Array.isArray(d.templates) && d.templates.length
    ? (d.templates as CardTemplate[])
    : buildCardTemplates(fieldNames);
  return {
    id: d.id,
    parentId: d.parentId ?? null,
    title: d.title,
    cardCount: cards.length,
    styleId: d.styleId ?? '',
    updatedAt: formatRelativeTimestamp(d.updatedAt),
    cards,
    fieldNames,
    css: d.css || '',
    templates,
  };
}

export function chatRecordToFlashcards(
  records: Array<Record<string, string>>,
  fieldNames: string[] = []
): Flashcard[] {
  const tempCards: Flashcard[] = records.map((values) => ({
    id: crypto.randomUUID(),
    values: values || {},
    fieldNames,
  }));
  const resolved = resolveFieldNames(tempCards, fieldNames);
  return tempCards.map((c) => noteToFlashcard({ id: c.id, values: c.values }, resolved));
}

// --- API Calls ---

export async function fetchDecks(): Promise<DeckNode[]> {
  const data = await apiJson<{ decks: BackendDeck[] }>('/api/decks');
  return (data.decks || []).map(mapBackendDeck);
}

export async function createDeckApi(deck: DeckNode): Promise<DeckNode> {
  const data = await apiJson<BackendDeck>('/api/decks', {
    method: 'POST',
    body: JSON.stringify({
      id: deck.id,
      title: deck.title,
      field_names: deck.fieldNames && deck.fieldNames.length ? deck.fieldNames : ['Питання', 'Відповідь'],
      css: deck.css || '',
      templates: deck.templates || [],
      parent_id: deck.parentId,
      style_id: deck.styleId || null,
    }),
  });
  return mapBackendDeck(data);
}

export async function updateDeckApi(deck: DeckNode): Promise<DeckNode> {
  const data = await apiJson<BackendDeck>(`/api/decks/${encodeURIComponent(deck.id)}`, {
    method: 'PUT',
    body: JSON.stringify({
      id: deck.id,
      title: deck.title,
      field_names: deck.fieldNames && deck.fieldNames.length ? deck.fieldNames : ['Питання', 'Відповідь'],
      css: deck.css || '',
      templates: deck.templates || [],
      parent_id: deck.parentId,
      style_id: deck.styleId || null,
    }),
  });
  return mapBackendDeck({ ...data, cards: data.cards ?? [] });
}

export async function moveDeckParentApi(deckId: string, parentId: string | null): Promise<DeckNode> {
  const data = await apiJson<BackendDeck>(`/api/decks/${encodeURIComponent(deckId)}/parent`, {
    method: 'PATCH',
    body: JSON.stringify({ parent_id: parentId }),
  });
  return mapBackendDeck({ ...data, cards: data.cards ?? [] });
}

export async function replaceDeckCardsApi(
  deckId: string,
  cards: Flashcard[],
  deckFieldNames: string[] = []
): Promise<BackendNote[]> {
  const payload = {
    cards: cards.map((c) => ({
      id: c.id,
      values: flashcardToNoteValues(c, deckFieldNames),
    })),
  };
  const data = await apiJson<{ cards: BackendNote[] }>(
    `/api/decks/${encodeURIComponent(deckId)}/cards`,
    {
      method: 'PUT',
      body: JSON.stringify(payload),
    }
  );
  return data.cards || [];
}

export async function deleteDeckApi(deckId: string): Promise<void> {
  await apiJson<{ deleted: boolean }>(`/api/decks/${encodeURIComponent(deckId)}`, {
    method: 'DELETE',
  });
}

export async function upsertNoteApi(
  deckId: string,
  card: Flashcard,
  deckFieldNames: string[] = []
): Promise<BackendNote> {
  return apiJson<BackendNote>(`/api/notes/${encodeURIComponent(card.id)}`, {
    method: 'PUT',
    body: JSON.stringify({
      deck_id: deckId,
      cards: [{ id: card.id, values: flashcardToNoteValues(card, deckFieldNames) }],
    }),
  });
}

export async function deleteNoteApi(noteId: string): Promise<void> {
  await apiJson<{ deleted: boolean }>(`/api/notes/${encodeURIComponent(noteId)}`, {
    method: 'DELETE',
  });
}

export async function fetchStyles(): Promise<CardStyle[]> {
  const data = await apiJson<{ styles: BackendStyle[] }>('/api/styles');
  return (data.styles || []).map((s, idx) => mapBackendStyle(s, idx));
}

export async function createStyleApi(style: CardStyle): Promise<CardStyle> {
  saveStyleLocalMeta(style.id, {
    description: style.description,
    accentHex: style.accentHex,
    surfacePreview: style.surfacePreview,
  });
  const data = await apiJson<BackendStyle>('/api/styles', {
    method: 'POST',
    body: JSON.stringify({
      id: style.id,
      name: style.name,
      css: style.cssSnippet,
      front_html: style.frontHtml || '',
      back_html: style.backHtml || '',
    }),
  });
  return mapBackendStyle(data);
}

export async function updateStyleApi(style: CardStyle): Promise<CardStyle> {
  saveStyleLocalMeta(style.id, {
    description: style.description,
    accentHex: style.accentHex,
    surfacePreview: style.surfacePreview,
  });
  const data = await apiJson<BackendStyle>(`/api/styles/${encodeURIComponent(style.id)}`, {
    method: 'PUT',
    body: JSON.stringify({
      id: style.id,
      name: style.name,
      css: style.cssSnippet,
      front_html: style.frontHtml || '',
      back_html: style.backHtml || '',
    }),
  });
  return mapBackendStyle(data);
}

export async function deleteStyleApi(styleId: string): Promise<void> {
  await apiJson<{ deleted: boolean }>(`/api/styles/${encodeURIComponent(styleId)}`, {
    method: 'DELETE',
  });
}

export async function sendChatMessageApi(params: {
  message: string;
  history: Array<{ role: 'user' | 'assistant'; content: string }>;
  styleName?: string;
  styleCss?: string;
  brainMode?: BrainMode;
  targetStyleId?: string;
  targetDeckId?: string;
  lastCards?: Array<Record<string, string>>;
  chatId?: string;
  jobId?: string;
  uiLang?: Language;
  file?: File;
  signal?: AbortSignal;
}): Promise<ChatApiResponse> {
  const form = new FormData();
  form.append('message', params.message);
  form.append('history', JSON.stringify(params.history));
  form.append('style_name', params.styleName || '');
  form.append('style_css', params.styleCss || '');
  form.append('brain_mode', params.brainMode || 'universal');
  form.append('ui_lang', params.uiLang || getCurrentLang());
  if (params.targetStyleId) form.append('target_style_id', params.targetStyleId);
  if (params.targetDeckId) form.append('target_deck_id', params.targetDeckId);
  if (params.chatId) form.append('chat_id', params.chatId);
  if (params.jobId) form.append('job_id', params.jobId);
  if (params.lastCards && params.lastCards.length > 0) {
    form.append('last_cards', JSON.stringify(params.lastCards));
  }
  if (params.file) {
    form.append('document', params.file);
  }
  return apiJson<ChatApiResponse>('/api/chat', {
    method: 'POST',
    body: form,
    signal: params.signal,
  });
}

export async function fetchChatJobApi(jobId: string): Promise<BackendJobSummary> {
  return apiJson<BackendJobSummary>(`/api/chat/jobs/${encodeURIComponent(jobId)}`);
}

export async function applyStyleProposalApi(
  styleId: string,
  payload: {
    css: string;
    name?: string;
    summary?: string;
    deck_id?: string;
    qfmt?: string;
    afmt?: string;
    front_html?: string;
    back_html?: string;
  }
): Promise<{ style: BackendStyle; version_id: string; history_count: number }> {
  return apiJson(`/api/styles/${encodeURIComponent(styleId)}/apply-proposal`, {
    method: 'POST',
    body: JSON.stringify(payload),
  });
}

export async function rollbackStyleApi(
  styleId: string,
  versionId?: string
): Promise<{ style: BackendStyle; restored_version_id: string; history_count: number }> {
  return apiJson(`/api/styles/${encodeURIComponent(styleId)}/rollback`, {
    method: 'POST',
    body: JSON.stringify(versionId ? { version_id: versionId } : {}),
  });
}

export async function uploadStyleBackgroundApi(
  styleId: string,
  file: File
): Promise<{ url: string; style: BackendStyle; version_id?: string | null }> {
  const form = new FormData();
  form.append('file', file);
  const res = await apiFetch(`/api/styles/${encodeURIComponent(styleId)}/background`, {
    method: 'POST',
    body: form,
  });
  if (!res.ok) {
    const err = await res.json().catch(() => ({}));
    throw new Error((err as { detail?: string }).detail || translate('toast.styleBgUploadFailed'));
  }
  return res.json();
}

export async function deleteStyleBackgroundApi(
  styleId: string
): Promise<{ style: BackendStyle; version_id?: string | null }> {
  return apiJson(`/api/styles/${encodeURIComponent(styleId)}/background`, {
    method: 'DELETE',
  });
}

export async function applyDeckOpsApi(
  deckId: string,
  operations: DeckOperation[],
  summary = ''
): Promise<{
  deck: BackendDeck;
  version_id: string;
  history_count: number;
  applied: { updated: number; added: number; deleted: number };
}> {
  return apiJson(`/api/decks/${encodeURIComponent(deckId)}/apply-ops`, {
    method: 'POST',
    body: JSON.stringify({ operations, summary }),
  });
}

export async function rollbackDeckApi(
  deckId: string,
  versionId?: string
): Promise<{ deck: BackendDeck; restored_version_id: string; history_count: number }> {
  return apiJson(`/api/decks/${encodeURIComponent(deckId)}/rollback`, {
    method: 'POST',
    body: JSON.stringify(versionId ? { version_id: versionId } : {}),
  });
}

export async function cancelChatGenerationApi(): Promise<void> {
  await apiJson('/api/chat/cancel', { method: 'POST' });
}

export async function fetchAvailableModelsApi(
  refresh = false
): Promise<AvailableModelsResponse> {
  const qs = refresh ? '?refresh=true' : '';
  return apiJson<AvailableModelsResponse>(`/api/system/models/available${qs}`);
}

export async function fetchUserModelChainApi(
  mode: BrainMode = 'universal'
): Promise<ModelChainConfigResponse> {
  return apiJson<ModelChainConfigResponse>(
    `/api/system/model-chain?mode=${encodeURIComponent(mode)}`
  );
}

export async function updateUserModelChainApi(
  models: Array<{ name: string; enabled: boolean }>,
  mode: BrainMode = 'universal'
): Promise<ModelChainConfigResponse> {
  return apiJson<ModelChainConfigResponse>('/api/system/model-chain', {
    method: 'PUT',
    body: JSON.stringify({ mode, models }),
  });
}

export async function resetUserModelChainApi(
  mode?: BrainMode
): Promise<ModelChainConfigResponse> {
  const qs = mode ? `?mode=${encodeURIComponent(mode)}` : '';
  return apiJson<ModelChainConfigResponse>(`/api/system/model-chain${qs}`, {
    method: 'DELETE',
  });
}

function inferProviderFromName(name: string): AiProviderName {
  const lower = name.toLowerCase();
  if (lower.startsWith('groq/')) return 'groq';
  if (lower.startsWith('openrouter/')) return 'openrouter';
  return 'gemini';
}

export async function fetchProcessStatusApi(): Promise<{
  isGenerating: boolean;
  activeModel: string;
  activeBrainMode: BrainMode;
  modelChain: ModelChainEntry[];
  events: ProcessEvent[];
  stepDescription: string;
  elapsedMs: number;
  activeJob: BackendJobSummary | null;
  completedJobs: BackendJobSummary[];
  isCustomChain: boolean;
  userModels: UserModelConfig[];
  modeChains?: Record<BrainMode, ModeChainInfo>;
  providers?: ProviderAvailability;
}> {
  const data = await apiJson<BackendProcessStatus>('/api/system/process-status');
  const statusMap = new Map((data.model_statuses || []).map((m) => [m.name, m]));
  const userModels = data.user_models || [];
  const userModelMap = new Map(userModels.map((m) => [m.name, m]));
  const enabledMap = new Map(userModels.map((m) => [m.name, m.enabled]));
  const orderedNames =
    userModels.length > 0 && !data.is_generating
      ? userModels.map((m) => m.name)
      : data.model_chain || [];

  const chain: ModelChainEntry[] = orderedNames.map((name, idx) => {
    const ms = statusMap.get(name);
    const um = userModelMap.get(name);
    const isEnabled = enabledMap.has(name) ? Boolean(enabledMap.get(name)) : true;
    let state: ModelChainEntry['state'] = ms?.state || (isEnabled ? 'ready' : 'skipped');
    if (!ms) {
      if (!isEnabled) {
        state = 'skipped';
      } else if (data.is_generating && data.active_model === name) {
        state = 'active';
      } else if (!data.is_generating && data.last_model === name && data.last_latency_ms > 0) {
        state = 'success';
      }
    } else if (!data.is_generating && state === 'active') {
      state = isEnabled ? 'ready' : 'skipped';
    }
    const latencyMs =
      ms?.latency_ms != null && ms.latency_ms > 0
        ? ms.latency_ms
        : state === 'success' && data.last_model === name && data.last_latency_ms > 0
          ? data.last_latency_ms
          : undefined;
    const provider = ms?.provider || um?.provider || inferProviderFromName(name);
    const modelTier = ms?.tier || um?.tier;
    const lower = name.toLowerCase();
    const quotaHint = localizeQuotaHint(
      ms?.quota_hint ||
        um?.quota_hint ||
        (provider === 'groq'
          ? 'Groq Free LPU'
          : provider === 'openrouter'
            ? 'OpenRouter Free'
            : lower.startsWith('gemma-')
              ? '16K TPM · 14.4K/д'
              : lower.includes('flash-lite')
                ? '250K TPM · 500/д'
                : '250K TPM · Free')
    );
    const roleLabel =
      idx === 0 ? translate('process.primary') : translate('process.fallbackLabel', { n: idx });
    return {
      id: `m-${idx}`,
      name,
      provider,
      modelTier,
      tier: `${roleLabel} · ${quotaHint}`,
      state,
      enabled: isEnabled,
      reason: ms?.reason ?? (!isEnabled ? translate('process.disabledByUser') : null),
      latencyMs,
      elapsedMs: data.is_generating && state === 'active' ? (ms?.elapsed_ms ?? 0) : 0,
      quotaStatus: ms?.quota_status ?? um?.quota_status ?? null,
    };
  });

  const events: ProcessEvent[] = (data.events || []).map((ev, idx) => ({
    id: `ev-${ev.timestamp ?? idx}-${idx}`,
    time: ev.time || '--:--:--',
    message: ev.text,
    level:
      ev.level === 'success'
        ? 'success'
        : ev.level === 'warning' || ev.level === 'error'
          ? 'warn'
          : 'info',
  }));

  return {
    isGenerating: Boolean(data.is_generating),
    activeModel: data.active_model || data.last_model || 'gemini-4-hydrogen',
    activeBrainMode: (data.brain_mode || 'universal') as BrainMode,
    modelChain: chain,
    events,
    stepDescription: data.step_description || '',
    elapsedMs: data.elapsed_ms || 0,
    activeJob: data.active_job || null,
    completedJobs: data.completed_jobs || [],
    isCustomChain: Boolean(data.is_custom_chain),
    userModels,
    modeChains: data.modes,
    providers: data.providers,
  };
}

function getAncestorsChain(deck: DeckNode, allDecks: DeckNode[]): Array<{ id: string; title: string }> {
  const byId = new Map(allDecks.map((d) => [d.id, d]));
  const chain: Array<{ id: string; title: string }> = [];
  const seen = new Set<string>([deck.id]);
  let cur = deck.parentId ? byId.get(deck.parentId) : undefined;
  while (cur && !seen.has(cur.id)) {
    seen.add(cur.id);
    chain.unshift({ id: cur.id, title: cur.title });
    cur = cur.parentId ? byId.get(cur.parentId) : undefined;
  }
  return chain;
}

function collectSubtreeDecks(rootId: string, allDecks: DeckNode[]): DeckNode[] {
  const result: DeckNode[] = [];
  const queue = [rootId];
  const seen = new Set<string>([rootId]);
  while (queue.length > 0) {
    const pid = queue.shift()!;
    for (const d of allDecks) {
      if (d.parentId === pid && !seen.has(d.id)) {
        seen.add(d.id);
        result.push(d);
        queue.push(d.id);
      }
    }
  }
  return result;
}

export async function exportDeckApkgApi(
  deck: DeckNode,
  allDecks: DeckNode[],
  styles: CardStyle[],
  includeSubtree: boolean
): Promise<Blob> {
  const styleFor = (styleId: string) => styles.find((s) => s.id === styleId);
  const deckStyle = styleFor(deck.styleId);
  const deckFieldNames = deck.fieldNames && deck.fieldNames.length ? deck.fieldNames : ['Питання', 'Відповідь'];

  const subtreeNodes = includeSubtree ? collectSubtreeDecks(deck.id, allDecks) : [];
  const payload = {
    deck_id: deck.id,
    title: deck.title,
    field_names: deckFieldNames,
    css: deck.css || deckStyle?.cssSnippet || '',
    templates: deck.templates || [],
    cards: deck.cards.map((c) => ({
      id: c.id,
      values: flashcardToNoteValues(c, deckFieldNames),
    })),
    ancestors: getAncestorsChain(deck, allDecks),
    style_name: deckStyle?.name || null,
    style_id: deck.styleId || null,
    front_html: deckStyle?.frontHtml || '',
    back_html: deckStyle?.backHtml || '',
    subtree: subtreeNodes.map((sub) => {
      const subStyle = styleFor(sub.styleId);
      const subFields = sub.fieldNames && sub.fieldNames.length ? sub.fieldNames : ['Питання', 'Відповідь'];
      return {
        deck_id: sub.id,
        id: sub.id,
        title: sub.title,
        field_names: subFields,
        css: sub.css || subStyle?.cssSnippet || '',
        templates: sub.templates || [],
        cards: sub.cards.map((c) => ({
          id: c.id,
          values: flashcardToNoteValues(c, subFields),
        })),
        ancestors: getAncestorsChain(sub, allDecks),
        style_name: subStyle?.name || null,
        style_id: sub.styleId || null,
        front_html: subStyle?.frontHtml || '',
        back_html: subStyle?.backHtml || '',
      };
    }),
  };

  const res = await apiFetch('/api/export-deck', {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify(payload),
  });
  if (!res.ok) {
    const errBody = (await res.json().catch(() => ({}))) as { detail?: string };
    throw new Error(errBody.detail || translate('toast.exportFailed'));
  }
  return res.blob();
}

// --- Підписки Free / Pro (Patreon + Telegram Stars) ---

export interface BillingProvidersInfo {
  patreonEnabled: boolean;
  telegramStarsEnabled: boolean;
  patreonConnected: boolean;
  telegramConnected: boolean;
  telegramBotUrl?: string | null;
  patreonCampaignUrl: string | null;
  starsAmount: number;
  priceMonthlyUsd: number;
  priceYearlyUsd: number;
}

export interface BillingStatus {
  plan: 'free' | 'pro';
  status: 'active' | 'past_due' | 'canceled' | 'expired';
  billingCycle: 'monthly' | 'yearly' | null;
  provider: 'patreon' | 'telegram_stars' | 'manual' | null;
  currentPeriodStart: string | null;
  currentPeriodEnd: string | null;
  cancelAtPeriodEnd: boolean;
  generationsUsed: number;
  generationsLimit: number;
  dailyLimit: number;
  perMinuteLimit: number;
  maxUploadBytes: number;
  maxUploadMb: number;
  resetAt: string;
  periodKey: string;
  providers: BillingProvidersInfo;
}

export async function fetchBillingStatusApi(): Promise<BillingStatus> {
  return apiJson<BillingStatus>('/api/billing/status');
}

export async function createPatreonCheckoutApi(
  billingCycle: 'monthly' | 'yearly' = 'monthly'
): Promise<{ url: string; mode: string; campaignUrl: string | null }> {
  return apiJson('/api/billing/checkout/patreon', {
    method: 'POST',
    body: JSON.stringify({ billingCycle }),
  });
}

export async function syncPatreonApi(): Promise<{
  synced: boolean;
  activated: boolean;
  oauthUrl?: string | null;
}> {
  return apiJson('/api/billing/patreon/sync', { method: 'POST' });
}

export async function createTelegramCheckoutApi(
  lang: 'uk' | 'en' = 'uk'
): Promise<{
  invoiceUrl: string;
  starsAmount: number;
  periodDays: number;
}> {
  return apiJson('/api/billing/checkout/telegram', {
    method: 'POST',
    body: JSON.stringify({ lang }),
  });
}

export async function cancelSubscriptionApi(): Promise<{
  canceled: boolean;
  cancelAtPeriodEnd?: boolean;
  currentPeriodEnd?: string | null;
  manageUrl?: string;
  message?: string;
}> {
  return apiJson('/api/billing/cancel', { method: 'POST' });
}
