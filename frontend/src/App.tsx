import { useCallback, useEffect, useRef, useState } from 'react';
import { AccountSettingsModal, type SettingsTab } from './demo/AccountSettingsModal';
import { ChatWorkspace } from './demo/ChatWorkspace';
import { ConfirmModal } from './demo/ConfirmModal';
import { CreateDeckModal } from './demo/CreateDeckModal';
import { DeckEditorModal } from './demo/DeckEditorModal';
import { LegalModal, type LegalDocType } from './demo/LegalModal';
import { LoginScreen, type AuthScreenMode, type AuthSubmitResult } from './demo/LoginScreen';
import { PreviewModal } from './demo/PreviewModal';
import { SaveDeckModal } from './demo/SaveDeckModal';
import { ProcessDrawer, StylesModal } from './demo/SecondaryModals';
import { Sidebar } from './demo/Sidebar';
import type {
  BrainMode,
  CardStyle,
  CardTemplate,
  ChatSession,
  DeckNode,
  DeckProposal,
  Flashcard,
  ModelChainEntry,
  ProcessEvent,
  StyleProposal,
} from './demo/types';
import { resolveFieldNames } from './lib/anki';
import { formatCount, getCurrentLang, localizeBackendMessage, translate, useI18n } from './lib/i18n';
import {
  ApiError,
  applyDeckOpsApi,
  applyStyleProposalApi,
  cancelChatGenerationApi,
  cancelSubscriptionApi,
  chatRecordToFlashcards,
  consumeAuthCallbackFromUrl,
  createDeckApi,
  createPatreonCheckoutApi,
  createStyleApi,
  createTelegramCheckoutApi,
  deleteDeckApi,
  deleteNoteApi,
  deleteStyleApi,
  exportDeckApkgApi,
  fetchAvailableModelsApi,
  fetchBillingStatusApi,
  fetchChatJobApi,
  fetchDecks,
  fetchProcessStatusApi,
  fetchStyles,
  getAccessToken,
  getStoredSession,
  mapBackendDeck,
  mapBackendStyle,
  moveDeckParentApi,
  replaceDeckCardsApi,
  requestPasswordReset,
  resendConfirmationEmail,
  resetUserModelChainApi,
  rollbackDeckApi,
  rollbackStyleApi,
  uploadStyleBackgroundApi,
  deleteStyleBackgroundApi,
  sendChatMessageApi,
  setSessionLostHandler,
  signIn,
  signOutRemotely,
  signUp,
  syncPatreonApi,
  updateDeckApi,
  updateStyleApi,
  updateUserAuth,
  updateUserModelChainApi,
  upsertNoteApi,
  type AuthCallbackResult,
  type AvailableModelSpec,
  type BillingStatus,
  type ModeChainInfo,
  type ProviderAvailability,
} from './lib/api';

const SHOW_DEMO_BAR = false;
const THEME_STORAGE_KEY = 'anki-ai-workspace-theme-v1';
const CHATS_STORAGE_PREFIX = 'anki.react.chats.v1.';
const SELECTED_STYLE_PREFIX = 'anki.react.style.v1.';

let initialCallbackPromise: Promise<AuthCallbackResult> | null = null;
function getInitialAuthCallback(): Promise<AuthCallbackResult> {
  if (!initialCallbackPromise) {
    initialCallbackPromise = consumeAuthCallbackFromUrl();
  }
  return initialCallbackPromise;
}

type AppScreen = 'checking' | 'login' | 'workspace';

interface ConfirmDialogState {
  title: string;
  description: string;
  confirmLabel: string;
  danger?: boolean;
  onConfirm: () => void;
}

function createFreshChat(): ChatSession {
  return {
    id: crypto.randomUUID(),
    title: translate('sidebar.newChat'),
    updatedAt: translate('common.justNow'),
    messages: [],
  };
}

function loadUserChats(userId: string | null): ChatSession[] {
  try {
    const raw = localStorage.getItem(`${CHATS_STORAGE_PREFIX}${userId || 'anon'}`);
    if (raw) {
      const parsed = JSON.parse(raw) as ChatSession[];
      if (Array.isArray(parsed) && parsed.length > 0) return parsed;
    }
  } catch {
    // ignore corrupted cache
  }
  return [createFreshChat()];
}

function saveUserChats(userId: string | null, chats: ChatSession[]) {
  try {
    localStorage.setItem(
      `${CHATS_STORAGE_PREFIX}${userId || 'anon'}`,
      JSON.stringify(chats.slice(0, 30))
    );
  } catch {
    // ignore storage errors
  }
}

function loadInitialTheme(): boolean {
  try {
    const saved = localStorage.getItem(THEME_STORAGE_KEY);
    if (saved === 'light') return false;
    if (saved === 'dark') return true;
  } catch {
    // ignore
  }
  return true;
}

function getLegalDocFromPathname(pathname: string): LegalDocType | null {
  const clean = pathname.replace(/\/+$/, '');
  if (clean === '/privacy' || clean.endsWith('/privacy')) return 'privacy';
  if (clean === '/terms' || clean.endsWith('/terms')) return 'terms';
  return null;
}

export default function App() {
  const { lang, t, fc } = useI18n();
  const [isDark, setIsDark] = useState<boolean>(loadInitialTheme);
  const [screen, setScreen] = useState<AppScreen>('checking');
  const [sidebarOpen, setSidebarOpen] = useState<boolean>(() =>
    typeof window !== 'undefined' ? window.innerWidth >= 1024 : true
  );
  const [userId, setUserId] = useState<string | null>(null);
  const [userEmail, setUserEmail] = useState<string>('');
  const [userDisplayName, setUserDisplayName] = useState<string>('');
  const [authNotice, setAuthNotice] = useState<string | null>(null);
  const [loginInitialMode, setLoginInitialMode] = useState<AuthScreenMode>('login');

  const [decks, setDecks] = useState<DeckNode[]>([]);
  const [styles, setStyles] = useState<CardStyle[]>([]);
  const [chats, setChats] = useState<ChatSession[]>(() => [createFreshChat()]);
  const [activeChatId, setActiveChatId] = useState<string>('');
  const [selectedStyleId, setSelectedStyleId] = useState<string>('');
  const [brainMode, setBrainMode] = useState<BrainMode>('universal');
  const [targetStyleId, setTargetStyleId] = useState<string>('');
  const [targetDeckId, setTargetDeckId] = useState<string>('');
  const [busyProposalIds, setBusyProposalIds] = useState<Record<string, boolean>>({});
  const busyProposalRef = useRef<Set<string>>(new Set());

  const [processEvents, setProcessEvents] = useState<ProcessEvent[]>([]);
  const [modelChain, setModelChain] = useState<ModelChainEntry[]>([]);
  const [activeModel, setActiveModel] = useState<string>('gemini-3.1-flash-lite');

  const [editingDeck, setEditingDeck] = useState<DeckNode | null>(null);
  const [createDeckModal, setCreateDeckModal] = useState<{ parentId: string | null } | null>(null);
  const [previewState, setPreviewState] = useState<{
    cards: Flashcard[];
    index: number;
    modelCss?: string;
    fieldNames?: string[];
    templates?: CardTemplate[];
    frontHtml?: string;
    backHtml?: string;
  } | null>(null);
  const [cardsToSave, setCardsToSave] = useState<Flashcard[] | null>(null);
  const [stylesOpen, setStylesOpen] = useState(false);
  const [processOpen, setProcessOpen] = useState(false);
  const [accountSettingsOpen, setAccountSettingsOpen] = useState(false);
  const [accountSettingsTab, setAccountSettingsTab] = useState<SettingsTab>('profile');
  const [standaloneLegalDoc, setStandaloneLegalDoc] = useState<LegalDocType | null>(() =>
    typeof window !== 'undefined' ? getLegalDocFromPathname(window.location.pathname) : null
  );
  const [legalModalDoc, setLegalModalDoc] = useState<LegalDocType | null>(null);
  const [billingStatus, setBillingStatus] = useState<BillingStatus | null>(null);
  const [confirmState, setConfirmState] = useState<ConfirmDialogState | null>(null);
  const [isGenerating, setIsGenerating] = useState(false);
  const [generatingChatId, setGeneratingChatId] = useState<string | null>(null);
  const [generationElapsedMs, setGenerationElapsedMs] = useState(0);
  const [liveThoughts, setLiveThoughts] = useState('');
  const [isCustomChain, setIsCustomChain] = useState(false);
  const [savingChain, setSavingChain] = useState(false);
  const [modeChains, setModeChains] = useState<Record<BrainMode, ModeChainInfo> | undefined>(undefined);
  const [availableModels, setAvailableModels] = useState<AvailableModelSpec[]>([]);
  const [providers, setProviders] = useState<ProviderAvailability | undefined>(undefined);
  const [loadingAvailableModels, setLoadingAvailableModels] = useState(false);
  const [toast, setToast] = useState<string | null>(null);

  const chatAbortRef = useRef<AbortController | null>(null);
  const activeGenerationChatIdRef = useRef<string | null>(null);
  const activeChatIdRef = useRef<string>(activeChatId);
  activeChatIdRef.current = activeChatId;
  const recoveringJobRef = useRef<string | null>(null);
  const noteSaveTimersRef = useRef<Map<string, number>>(new Map());
  const decksRef = useRef<DeckNode[]>(decks);
  decksRef.current = decks;

  useEffect(() => {
    const root = document.documentElement;
    if (isDark) {
      root.classList.add('dark');
    } else {
      root.classList.remove('dark');
    }
    try {
      localStorage.setItem(THEME_STORAGE_KEY, isDark ? 'dark' : 'light');
    } catch {
      // ignore
    }
  }, [isDark]);

  useEffect(() => {
    const onPopState = () => {
      setStandaloneLegalDoc(getLegalDocFromPathname(window.location.pathname));
    };
    window.addEventListener('popstate', onPopState);
    return () => window.removeEventListener('popstate', onPopState);
  }, []);

  const showToast = useCallback((msg: string) => {
    setToast(msg);
    window.setTimeout(() => {
      setToast((prev) => (prev === msg ? null : prev));
    }, 3000);
  }, []);

  const getPendingJobKey = useCallback(
    (uid?: string | null) => `anki_pending_job_${uid ?? userId ?? 'anon'}`,
    [userId]
  );

  const readPendingJob = useCallback(
    (uid?: string | null): { jobId: string; chatId: string; brainMode: BrainMode; prompt?: string } | null => {
      try {
        const raw = localStorage.getItem(getPendingJobKey(uid));
        if (!raw) return null;
        return JSON.parse(raw);
      } catch {
        return null;
      }
    },
    [getPendingJobKey]
  );

  const writePendingJob = useCallback(
    (job: { jobId: string; chatId: string; brainMode: BrainMode; prompt?: string } | null, uid?: string | null) => {
      try {
        const key = getPendingJobKey(uid);
        if (job) localStorage.setItem(key, JSON.stringify(job));
        else localStorage.removeItem(key);
      } catch {
        // ignore
      }
    },
    [getPendingJobKey]
  );

  const applyChatResultToChat = useCallback(
    (
      targetChatId: string,
      response: Awaited<ReturnType<typeof sendChatMessageApi>>,
      mode: BrainMode,
      fallbackModel: string
    ) => {
      const fieldNames = response.model?.field_names || [];
      const generatedCards = chatRecordToFlashcards(response.cards || [], fieldNames);
      const isRawJsonReply = /^\s*\{[\s\S]*\}\s*$/.test(String(response.reply || '').trim());
      const replyText =
        generatedCards.length > 0 && isRawJsonReply
          ? translate('chat.generatedReply', { count: formatCount(generatedCards.length, 'cards') })
          : response.reply
            ? localizeBackendMessage(response.reply)
            : translate('chat.replyReceived');

      setChats((prev) =>
        prev.map((c) =>
          c.id === targetChatId
            ? {
                ...c,
                messages: [
                  ...c.messages,
                  {
                    id: `a-${Date.now()}`,
                    role: 'assistant',
                    text: replyText,
                    thoughts: response.thoughts || undefined,
                    timestamp: new Date().toLocaleTimeString(getCurrentLang() === 'en' ? 'en-US' : 'uk-UA', {
                      hour: '2-digit',
                      minute: '2-digit',
                    }),
                    brainMode: mode,
                    modelUsed: response.model_used || fallbackModel,
                    modelCss: response.model?.css || '',
                    fieldNames,
                    cards: generatedCards.length > 0 ? generatedCards : undefined,
                    styleProposal: response.style_proposal || undefined,
                    deckProposal: response.deck_proposal || undefined,
                  },
                ],
              }
            : c
        )
      );
      if (response.model_used) {
        setActiveModel(response.model_used);
      }
    },
    []
  );

  const recoverJobIfNeeded = useCallback(
    async (jobId: string, targetChatId: string, mode: BrainMode, promptText?: string, uid?: string | null) => {
      if (recoveringJobRef.current === jobId) return;
      try {
        const job = await fetchChatJobApi(jobId);
        if (job.status === 'running') {
          setIsGenerating(true);
          setGeneratingChatId(job.chat_id || targetChatId || null);
          setActiveModel(job.active_model || 'gemini-3.1-flash-lite');
          setGenerationElapsedMs(job.elapsed_ms || 0);
          setLiveThoughts(job.live_thoughts || '');
          return;
        }
        recoveringJobRef.current = jobId;
        writePendingJob(null, uid);
        setIsGenerating(false);
        setGeneratingChatId(null);
        setLiveThoughts('');
        setGenerationElapsedMs(0);

        if (job.status === 'completed' && job.result) {
          applyChatResultToChat(targetChatId, job.result, mode, job.active_model || 'gemini-3.1-flash-lite');
        } else if (job.status === 'failed' || job.status === 'cancelled') {
          const msgText =
            job.status === 'cancelled'
              ? translate('chat.stoppedByUser')
              : job.error
                ? localizeBackendMessage(job.error)
                : translate('chat.serverError');
          setChats((prev) =>
            prev.map((c) =>
              c.id === targetChatId
                ? {
                    ...c,
                    messages: [
                      ...c.messages,
                      {
                        id: `err-${Date.now()}`,
                        role: 'assistant',
                        text: msgText,
                        timestamp: new Date().toLocaleTimeString(getCurrentLang() === 'en' ? 'en-US' : 'uk-UA', {
                          hour: '2-digit',
                          minute: '2-digit',
                        }),
                        isError: true,
                        retryPrompt: promptText,
                      },
                    ],
                  }
                : c
            )
          );
        }
      } catch {
        // 404 або мережа — прибираємо застарілий pendingJob
        writePendingJob(null, uid);
        if (!chatAbortRef.current) {
          setIsGenerating(false);
          setGeneratingChatId(null);
          setLiveThoughts('');
        }
      }
    },
    [applyChatResultToChat, writePendingJob]
  );

  const refreshProcessStatus = useCallback(async () => {
    try {
      const status = await fetchProcessStatusApi();
      setModelChain(status.modelChain);
      setActiveModel(status.activeModel);
      setIsCustomChain(status.isCustomChain);
      if (status.modeChains) {
        setModeChains(status.modeChains);
      }
      if (status.providers) {
        setProviders(status.providers);
      }
      setGenerationElapsedMs(status.elapsedMs || 0);
      if (status.events.length > 0) {
        setProcessEvents(status.events);
      }

      if (status.activeJob) {
        setIsGenerating(true);
        setGeneratingChatId(status.activeJob.chat_id || activeGenerationChatIdRef.current || null);
        setLiveThoughts(status.activeJob.live_thoughts || '');
        setGenerationElapsedMs(status.activeJob.elapsed_ms || status.elapsedMs || 0);
        const existingPending = readPendingJob();
        if (!existingPending || existingPending.jobId !== status.activeJob.job_id) {
          writePendingJob({
            jobId: status.activeJob.job_id,
            chatId: status.activeJob.chat_id || activeChatIdRef.current,
            brainMode: status.activeJob.brain_mode || 'universal',
            prompt: status.activeJob.prompt_preview,
          });
        }
      } else {
        const pending = readPendingJob();
        if (pending && !chatAbortRef.current) {
          await recoverJobIfNeeded(pending.jobId, pending.chatId, pending.brainMode, pending.prompt);
        } else if (!chatAbortRef.current) {
          setIsGenerating(false);
          setGeneratingChatId(null);
          setLiveThoughts('');
        }
      }
    } catch {
      // non-fatal background telemetry
    }
  }, [readPendingJob, recoverJobIfNeeded, writePendingJob]);

  const loadWorkspaceData = useCallback(
    async (uid: string | null, email: string | null, displayName?: string | null) => {
      setUserId(uid);
      setUserEmail(email || '');
      setUserDisplayName(displayName || '');

      const restoredChats = loadUserChats(uid);
      setChats(restoredChats);
      const pending = readPendingJob(uid);
      let storedChatId: string | null = null;
      try {
        storedChatId = localStorage.getItem(`anki_active_chat_${uid || 'anon'}`);
      } catch {
        storedChatId = null;
      }
      const initialChatId =
        pending?.chatId && restoredChats.some((c) => c.id === pending.chatId)
          ? pending.chatId
          : storedChatId && restoredChats.some((c) => c.id === storedChatId)
            ? storedChatId
            : restoredChats[0].id;
      setActiveChatId(initialChatId);

      try {
        const storedStyle = localStorage.getItem(`${SELECTED_STYLE_PREFIX}${uid || 'anon'}`);
        if (storedStyle !== null) setSelectedStyleId(storedStyle);
      } catch {
        // ignore
      }

      const [loadedDecks, loadedStyles, loadedBilling] = await Promise.all([
        fetchDecks(),
        fetchStyles(),
        fetchBillingStatusApi().catch(() => null),
      ]);
      setDecks(loadedDecks);
      setStyles(loadedStyles);
      if (loadedBilling) setBillingStatus(loadedBilling);
      await refreshProcessStatus();
    },
    [refreshProcessStatus]
  );

  const refreshBillingStatus = useCallback(async () => {
    try {
      const next = await fetchBillingStatusApi();
      setBillingStatus(next);
    } catch {
      // non-fatal
    }
  }, []);

  const handleCheckoutPatreon = useCallback(
    async (cycle: 'monthly' | 'yearly') => {
      try {
        const res = await createPatreonCheckoutApi(cycle);
        if (res.url) {
          window.location.assign(res.url);
        }
      } catch (err) {
        showToast(err instanceof Error ? err.message : t('chat.serverError'));
      }
    },
    [showToast, t]
  );

  const handleSyncPatreon = useCallback(async () => {
    try {
      const res = await syncPatreonApi();
      if (res.oauthUrl) {
        window.location.assign(res.oauthUrl);
        return;
      }
      await refreshBillingStatus();
      showToast(res.activated ? t('settings.patreonSyncedPro') : t('settings.patreonSyncedFree'));
    } catch (err) {
      showToast(err instanceof Error ? err.message : t('chat.serverError'));
    }
  }, [refreshBillingStatus, showToast, t]);

  const handleCheckoutTelegram = useCallback(async () => {
    try {
      const res = await createTelegramCheckoutApi(lang);
      if (res.invoiceUrl) {
        window.open(res.invoiceUrl, '_blank', 'noopener,noreferrer');
        showToast(t('settings.starsInvoiceOpened'));
      }
    } catch (err) {
      showToast(err instanceof Error ? err.message : t('chat.serverError'));
    }
  }, [lang, showToast, t]);

  const handleCancelSubscription = useCallback(async () => {
    try {
      const res = await cancelSubscriptionApi();
      if (res.manageUrl) {
        window.open(res.manageUrl, '_blank', 'noopener,noreferrer');
      }
      await refreshBillingStatus();
      if (res.message) {
        showToast(localizeBackendMessage(res.message, lang));
      }
    } catch (err) {
      showToast(err instanceof Error ? localizeBackendMessage(err.message, lang) : t('chat.serverError'));
    }
  }, [lang, refreshBillingStatus, showToast, t]);

  // Persist chats per user
  useEffect(() => {
    if (screen === 'workspace' && chats.length > 0) {
      saveUserChats(userId, chats);
    }
  }, [chats, screen, userId]);

  useEffect(() => {
    if (screen !== 'workspace' || !activeChatId) return;
    try {
      localStorage.setItem(`anki_active_chat_${userId || 'anon'}`, activeChatId);
    } catch {
      // ignore
    }
  }, [activeChatId, screen, userId]);

  useEffect(() => {
    if (screen !== 'workspace') return;
    try {
      localStorage.setItem(`${SELECTED_STYLE_PREFIX}${userId || 'anon'}`, selectedStyleId);
    } catch {
      // ignore
    }
  }, [selectedStyleId, screen, userId]);

  // Initial auth bootstrap
  useEffect(() => {
    setSessionLostHandler(() => {
      setAuthNotice(translate('auth.notice.sessionExpired'));
      setLoginInitialMode('login');
      setScreen('login');
    });

    (async () => {
      try {
        const callback = await getInitialAuthCallback();
        if (callback.kind === 'error') {
          setAuthNotice(callback.message);
          setLoginInitialMode('login');
          setScreen('login');
          return;
        }
        if (callback.kind === 'recovery') {
          setAuthNotice(null);
          setLoginInitialMode('reset_password');
          setScreen('login');
          return;
        }
        if (callback.kind === 'session') {
          await loadWorkspaceData(
            callback.session.userId,
            callback.session.email,
            callback.session.displayName
          );
          setLoginInitialMode('login');
          setScreen('workspace');
          showToast(
            callback.type === 'signup'
              ? translate('auth.toast.emailConfirmed')
              : translate('auth.toast.signedIn')
          );
          return;
        }

        const existing = getStoredSession();
        if (!existing) {
          setLoginInitialMode('login');
          setScreen('login');
          return;
        }

        const token = await getAccessToken();
        if (!token) {
          setLoginInitialMode('login');
          setScreen('login');
          return;
        }
        await loadWorkspaceData(existing.userId, existing.email, existing.displayName);
        setLoginInitialMode('login');
        setScreen('workspace');
      } catch (err) {
        setAuthNotice(err instanceof Error ? err.message : translate('auth.notice.sessionExpired'));
        setLoginInitialMode('login');
        setScreen('login');
      }
    })();

    return () => {
      setSessionLostHandler(null);
    };
  }, [loadWorkspaceData, showToast]);

  // Handle Patreon OAuth redirect flag (?billing=patreon_ok|patreon_linked|patreon_error)
  useEffect(() => {
    if (screen !== 'workspace') return;
    const params = new URLSearchParams(window.location.search);
    const billingFlag = params.get('billing');
    if (!billingFlag) return;

    params.delete('billing');
    const nextSearch = params.toString();
    const cleanUrl = `${window.location.pathname}${nextSearch ? `?${nextSearch}` : ''}${window.location.hash || ''}`;
    window.history.replaceState(null, '', cleanUrl);

    if (billingFlag === 'patreon_ok') {
      showToast(t('settings.patreonCallbackOk'));
      setAccountSettingsTab('billing');
      setAccountSettingsOpen(true);
      void refreshBillingStatus();
    } else if (billingFlag === 'patreon_linked') {
      showToast(t('settings.patreonCallbackLinked'));
      setAccountSettingsTab('billing');
      setAccountSettingsOpen(true);
      void refreshBillingStatus();
    } else if (billingFlag === 'patreon_error') {
      showToast(t('settings.patreonCallbackError'));
    }
  }, [screen, refreshBillingStatus, showToast, t]);

  // Auto-refresh billing status when user returns from Telegram Stars / external checkout
  useEffect(() => {
    if (screen !== 'workspace' || !accountSettingsOpen || accountSettingsTab !== 'billing') return;
    const handleReturn = () => {
      if (document.visibilityState === 'visible') {
        void refreshBillingStatus();
      }
    };
    window.addEventListener('focus', handleReturn);
    document.addEventListener('visibilitychange', handleReturn);
    return () => {
      window.removeEventListener('focus', handleReturn);
      document.removeEventListener('visibilitychange', handleReturn);
    };
  }, [screen, accountSettingsOpen, accountSettingsTab, refreshBillingStatus]);

  // Poll process status while drawer is open or generating
  useEffect(() => {
    if (screen !== 'workspace') return;
    if (!processOpen && !isGenerating) return;
    refreshProcessStatus();
    const timer = window.setInterval(refreshProcessStatus, 1000);
    return () => window.clearInterval(timer);
  }, [screen, processOpen, isGenerating, refreshProcessStatus]);

  useEffect(() => {
    return () => {
      chatAbortRef.current?.abort();
      for (const t of noteSaveTimersRef.current.values()) {
        window.clearTimeout(t);
      }
    };
  }, []);

  const handleAuthSubmit = async (
    email: string,
    password: string,
    mode: 'login' | 'signup',
    displayName?: string
  ): Promise<AuthSubmitResult | void> => {
    setAuthNotice(null);
    if (mode === 'signup') {
      const res = await signUp(email, password, displayName);
      if (res.alreadyRegistered) {
        return { alreadyRegistered: true };
      }
      if (res.needsConfirmation || !res.session) {
        return { needsConfirmation: true };
      }
      await loadWorkspaceData(res.session.userId, res.session.email, res.session.displayName);
      setLoginInitialMode('login');
      setScreen('workspace');
      showToast(t('auth.toast.welcome', { name: res.session.displayName || res.session.email || email }));
      return;
    }

    const session = await signIn(email, password);
    await loadWorkspaceData(session.userId, session.email, session.displayName);
    setLoginInitialMode('login');
    setScreen('workspace');
    showToast(t('auth.toast.welcome', { name: session.displayName || session.email || email }));
  };

  const handleCompletePasswordReset = async (newPassword: string) => {
    const updated = await updateUserAuth({ password: newPassword });
    await loadWorkspaceData(updated.userId, updated.email, updated.displayName);
    setLoginInitialMode('login');
    setScreen('workspace');
    showToast(t('auth.toast.passwordUpdated'));
  };

  const handleUpdateDisplayName = async (name: string) => {
    const updated = await updateUserAuth({ displayName: name });
    setUserDisplayName(updated.displayName ?? name);
  };

  const setProposalBusy = (msgId: string, busy: boolean) => {
    if (busy) busyProposalRef.current.add(msgId);
    else busyProposalRef.current.delete(msgId);
    setBusyProposalIds((prev) => ({ ...prev, [msgId]: busy }));
  };

  const clearPendingNoteTimers = () => {
    for (const timer of noteSaveTimersRef.current.values()) {
      window.clearTimeout(timer);
    }
    noteSaveTimersRef.current.clear();
  };

  const handleApplyStyleProposal = async (msgId: string, proposal: StyleProposal) => {
    if (busyProposalRef.current.has(msgId)) return;
    setProposalBusy(msgId, true);
    try {
      const res = await applyStyleProposalApi(proposal.style_id, {
        css: proposal.proposed_css,
        name: proposal.style_name,
        summary: (proposal.diff_summary || []).join('; '),
        front_html: proposal.proposed_front_html,
        back_html: proposal.proposed_back_html,
      });
      const updatedStyle = mapBackendStyle(res.style);
      setStyles((prev) => prev.map((s) => (s.id === updatedStyle.id ? updatedStyle : s)));
      setDecks((prev) =>
        prev.map((d) =>
          d.styleId === updatedStyle.id ? { ...d, css: updatedStyle.cssSnippet } : d
        )
      );
      setChats((prev) =>
        prev.map((c) => ({
          ...c,
          messages: c.messages.map((m) =>
            m.id === msgId
              ? { ...m, appliedStyleVersionId: res.version_id, styleRolledBack: false }
              : m
          ),
        }))
      );
      showToast(t('toast.styleApplied', { name: updatedStyle.name }));
    } catch (err) {
      showToast(err instanceof Error ? err.message : t('toast.styleApplyFailed'));
    } finally {
      setProposalBusy(msgId, false);
    }
  };

  const handleRollbackStyleProposal = async (
    msgId: string,
    styleId: string,
    versionId?: string
  ) => {
    if (busyProposalRef.current.has(msgId)) return;
    setProposalBusy(msgId, true);
    try {
      const res = await rollbackStyleApi(styleId, versionId);
      const restored = mapBackendStyle(res.style);
      setStyles((prev) => prev.map((s) => (s.id === restored.id ? restored : s)));
      setDecks((prev) =>
        prev.map((d) => (d.styleId === restored.id ? { ...d, css: restored.cssSnippet } : d))
      );
      setChats((prev) =>
        prev.map((c) => ({
          ...c,
          messages: c.messages.map((m) =>
            m.id === msgId
              ? { ...m, appliedStyleVersionId: undefined, styleRolledBack: true }
              : m
          ),
        }))
      );
      showToast(t('toast.styleRolledBack', { name: restored.name }));
    } catch (err) {
      showToast(err instanceof Error ? err.message : t('toast.styleRollbackFailed'));
    } finally {
      setProposalBusy(msgId, false);
    }
  };

  const handleApplyDeckProposal = async (msgId: string, proposal: DeckProposal) => {
    if (busyProposalRef.current.has(msgId)) return;
    setProposalBusy(msgId, true);
    clearPendingNoteTimers();
    try {
      const res = await applyDeckOpsApi(
        proposal.deck_id,
        proposal.operations,
        `AI: +${proposal.added} / ~${proposal.updated} / -${proposal.deleted}`
      );
      const updatedDeck = mapBackendDeck(res.deck);
      setDecks((prev) => prev.map((d) => (d.id === updatedDeck.id ? updatedDeck : d)));
      if (editingDeck?.id === updatedDeck.id) setEditingDeck(updatedDeck);
      setChats((prev) =>
        prev.map((c) => ({
          ...c,
          messages: c.messages.map((m) =>
            m.id === msgId
              ? { ...m, appliedDeckVersionId: res.version_id, deckRolledBack: false }
              : m
          ),
        }))
      );
      showToast(t('toast.deckApplied', { title: updatedDeck.title }));
    } catch (err) {
      showToast(err instanceof Error ? err.message : t('toast.deckApplyFailed'));
    } finally {
      setProposalBusy(msgId, false);
    }
  };

  const handleRollbackDeckProposal = async (
    msgId: string,
    deckId: string,
    versionId?: string
  ) => {
    if (busyProposalRef.current.has(msgId)) return;
    setProposalBusy(msgId, true);
    clearPendingNoteTimers();
    try {
      const res = await rollbackDeckApi(deckId, versionId);
      const restoredDeck = mapBackendDeck(res.deck);
      setDecks((prev) => prev.map((d) => (d.id === restoredDeck.id ? restoredDeck : d)));
      if (editingDeck?.id === restoredDeck.id) setEditingDeck(restoredDeck);
      setChats((prev) =>
        prev.map((c) => ({
          ...c,
          messages: c.messages.map((m) =>
            m.id === msgId
              ? { ...m, appliedDeckVersionId: undefined, deckRolledBack: true }
              : m
          ),
        }))
      );
      showToast(t('toast.deckRolledBack', { title: restoredDeck.title }));
    } catch (err) {
      showToast(err instanceof Error ? err.message : t('toast.deckRollbackFailed'));
    } finally {
      setProposalBusy(msgId, false);
    }
  };

  const handleLogout = async () => {
    await signOutRemotely();
    setDecks([]);
    setStyles([]);
    setUserDisplayName('');
    setAuthNotice(null);
    setLoginInitialMode('login');
    setEditingDeck(null);
    setAccountSettingsOpen(false);
    setScreen('login');
  };

  const activeChat = chats.find((c) => c.id === activeChatId) ?? chats[0];

  const handleNewChat = () => {
    const next = createFreshChat();
    setChats((prev) => [next, ...prev]);
    setActiveChatId(next.id);
    if (window.innerWidth < 1024) setSidebarOpen(false);
  };

  const handleSendMessage = async (
    text: string,
    attachmentName?: string,
    file?: File
  ) => {
    const nowShort = new Date().toLocaleTimeString(getCurrentLang() === 'en' ? 'en-US' : 'uk-UA', {
      hour: '2-digit',
      minute: '2-digit',
    });
    const targetChatId = activeChat.id;

    const historyPayload = activeChat.messages.slice(-10).map((m) => ({
      role: m.role,
      content: m.text,
    }));

    const userMsg = {
      id: `u-${Date.now()}`,
      role: 'user' as const,
      text,
      attachmentName,
      timestamp: nowShort,
    };

    setChats((prev) =>
      prev.map((c) =>
        c.id === targetChatId
          ? {
              ...c,
              title: c.messages.length === 0 ? text.slice(0, 44) : c.title,
              updatedAt: t('common.todayAt', { time: nowShort }),
              messages: [...c.messages, userMsg],
            }
          : c
      )
    );

    chatAbortRef.current?.abort();
    const controller = new AbortController();
    const jobId = crypto.randomUUID();
    chatAbortRef.current = controller;
    activeGenerationChatIdRef.current = targetChatId;
    setIsGenerating(true);
    setGeneratingChatId(targetChatId);
    setGenerationElapsedMs(0);
    setLiveThoughts('');
    writePendingJob({ jobId, chatId: targetChatId, brainMode, prompt: text });

    const chosenStyle = styles.find((s) => s.id === selectedStyleId);
    const effectiveStyleId = targetStyleId || selectedStyleId || styles[0]?.id || '';
    const effectiveDeckId = targetDeckId || decks[0]?.id || '';
    const lastCardMsg = [...activeChat.messages]
      .reverse()
      .find((m) => m.cards && m.cards.length > 0);
    const lastCardsPayload = lastCardMsg?.cards?.map((c) => c.values);

    try {
      const response = await sendChatMessageApi({
        message: text,
        history: historyPayload,
        styleName: chosenStyle?.name || '',
        styleCss: chosenStyle?.cssSnippet || '',
        brainMode,
        targetStyleId:
          brainMode === 'style'
            ? effectiveStyleId
            : brainMode === 'import'
              ? (selectedStyleId || undefined)
              : undefined,
        targetDeckId:
          brainMode === 'deck'
            ? effectiveDeckId
            : brainMode === 'style' && editingDeck?.id
              ? editingDeck.id
              : undefined,
        lastCards: brainMode === 'universal' ? lastCardsPayload : undefined,
        chatId: targetChatId,
        jobId,
        file,
        signal: controller.signal,
      });

      recoveringJobRef.current = response.job_id || jobId;
      writePendingJob(null);
      applyChatResultToChat(targetChatId, response, brainMode, activeModel);
      await refreshProcessStatus();
      void refreshBillingStatus();
    } catch (err) {
      writePendingJob(null);
      void refreshBillingStatus();
      const aborted =
        err instanceof DOMException && err.name === 'AbortError';
      const errCode = err instanceof ApiError ? err.code : undefined;
      const errMsg = aborted
        ? t('chat.stoppedByUser')
        : err instanceof Error
          ? localizeBackendMessage(err.message)
          : t('chat.serverError');

      setChats((prev) =>
        prev.map((c) =>
          c.id === targetChatId
            ? {
                ...c,
                messages: [
                  ...c.messages,
                  {
                    id: `err-${Date.now()}`,
                    role: 'assistant',
                    text: errMsg,
                    timestamp: new Date().toLocaleTimeString(getCurrentLang() === 'en' ? 'en-US' : 'uk-UA', {
                      hour: '2-digit',
                      minute: '2-digit',
                    }),
                    isError: true,
                    errorCode: errCode,
                    retryPrompt: text,
                    attachmentName,
                  },
                ],
              }
            : c
        )
      );
    } finally {
      if (chatAbortRef.current === controller) {
        chatAbortRef.current = null;
        activeGenerationChatIdRef.current = null;
        setIsGenerating(false);
        setGeneratingChatId(null);
        setLiveThoughts('');
        setGenerationElapsedMs(0);
      }
    }
  };

  const loadAvailableModels = useCallback(async (force = false) => {
    setLoadingAvailableModels(true);
    try {
      const res = await fetchAvailableModelsApi(force);
      setAvailableModels(res.models || []);
      if (res.providers) {
        setProviders(res.providers);
      }
      if (force) {
        showToast(translate('toast.catalogUpdated', { count: res.models?.length || 0 }));
      }
    } catch {
      if (force) {
        showToast(translate('toast.catalogUpdateFailed'));
      }
    } finally {
      setLoadingAvailableModels(false);
    }
  }, [showToast]);

  useEffect(() => {
    if (processOpen && availableModels.length === 0) {
      void loadAvailableModels(false);
    }
  }, [processOpen, availableModels.length, loadAvailableModels]);

  const handleUpdateModelChain = async (
    models: Array<{ name: string; enabled: boolean }>,
    mode: BrainMode = 'universal'
  ) => {
    setSavingChain(true);
    try {
      const res = await updateUserModelChainApi(models, mode);
      setIsCustomChain(res.is_custom);
      if (res.modes) {
        setModeChains(res.modes);
      }
      await refreshProcessStatus();
      showToast(t('toast.chainSaved', { mode: t(`process.tab.${mode}`) }));
    } catch (err) {
      showToast(err instanceof Error ? err.message : t('toast.chainSaveFailed'));
    } finally {
      setSavingChain(false);
    }
  };

  const handleResetModelChain = async (mode: BrainMode = 'universal') => {
    setSavingChain(true);
    try {
      const res = await resetUserModelChainApi(mode);
      setIsCustomChain(res.is_custom);
      if (res.modes) {
        setModeChains(res.modes);
      }
      await refreshProcessStatus();
      showToast(t('toast.chainReset', { mode: t(`process.tab.${mode}`) }));
    } catch (err) {
      showToast(err instanceof Error ? err.message : t('toast.chainResetFailed'));
    } finally {
      setSavingChain(false);
    }
  };

  const handleCancelGeneration = async () => {
    writePendingJob(null);
    chatAbortRef.current?.abort();
    chatAbortRef.current = null;
    activeGenerationChatIdRef.current = null;
    setIsGenerating(false);
    setGeneratingChatId(null);
    setLiveThoughts('');
    setGenerationElapsedMs(0);
    try {
      await cancelChatGenerationApi();
    } catch {
      // ignore if already idle
    }
    await refreshProcessStatus();
    showToast(t('toast.generationStopped'));
  };

  const handleCreateDeck = async (title: string, parentId: string | null): Promise<void> => {
    const trimmedTitle = title.trim();
    if (!trimmedTitle) return;

    const newDeck: DeckNode = {
      id: crypto.randomUUID(),
      parentId,
      title: trimmedTitle,
      cardCount: 0,
      styleId: selectedStyleId || '',
      updatedAt: t('common.justNow'),
      cards: [],
      fieldNames: [t('common.question'), t('common.answer')],
      css: styles.find((s) => s.id === selectedStyleId)?.cssSnippet || '',
      templates: [],
    };

    const saved = await createDeckApi(newDeck);
    const createdDeck: DeckNode = { ...saved, cards: [] };
    setDecks((prev) => [...prev, createdDeck]);
    setEditingDeck(createdDeck);
    if (window.innerWidth < 1024) setSidebarOpen(false);
    showToast(t('toast.deckCreated'));
  };

  const handleUpdateDeck = (updated: DeckNode) => {
    const previous = decksRef.current.find((d) => d.id === updated.id);
    setDecks((prev) => prev.map((d) => (d.id === updated.id ? updated : d)));
    setEditingDeck(updated);

    if (!previous) return;

    // 1. Parent changed
    if (previous.parentId !== updated.parentId) {
      moveDeckParentApi(updated.id, updated.parentId).catch((err) => {
        setDecks((prev) => prev.map((d) => (d.id === previous.id ? previous : d)));
        setEditingDeck(previous);
        showToast(err instanceof Error ? err.message : t('toast.deckMoveFailed'));
      });
    }

    // 2. Deck metadata / style / css / fieldNames changed
    const fieldNamesChanged =
      JSON.stringify(previous.fieldNames ?? []) !== JSON.stringify(updated.fieldNames ?? []);
    if (
      previous.title !== updated.title ||
      previous.styleId !== updated.styleId ||
      previous.css !== updated.css ||
      fieldNamesChanged
    ) {
      const styleObj = styles.find((s) => s.id === updated.styleId);
      const nextDeckPayload: DeckNode = {
        ...updated,
        css:
          previous.styleId !== updated.styleId && styleObj
            ? styleObj.cssSnippet
            : updated.css,
      };
      updateDeckApi(nextDeckPayload).catch((err) => {
        showToast(err instanceof Error ? err.message : t('toast.deckUpdateFailed'));
      });
    }

    // 3. Notes diff: added / deleted / edited
    const prevMap = new Map(previous.cards.map((c) => [c.id, c]));
    const nextMap = new Map(updated.cards.map((c) => [c.id, c]));

    for (const prevCard of previous.cards) {
      if (!nextMap.has(prevCard.id)) {
        deleteNoteApi(prevCard.id).catch((err) => {
          showToast(err instanceof Error ? err.message : t('toast.cardDeleteFailed'));
        });
      }
    }

    for (const nextCard of updated.cards) {
      const oldCard = prevMap.get(nextCard.id);
      if (!oldCard) {
        upsertNoteApi(updated.id, nextCard, updated.fieldNames).catch((err) => {
          showToast(err instanceof Error ? err.message : t('toast.cardSaveFailed'));
        });
      } else if (JSON.stringify(oldCard.values) !== JSON.stringify(nextCard.values)) {
        const prevTimer = noteSaveTimersRef.current.get(nextCard.id);
        if (prevTimer) window.clearTimeout(prevTimer);
        const timer = window.setTimeout(() => {
          noteSaveTimersRef.current.delete(nextCard.id);
          upsertNoteApi(updated.id, nextCard, updated.fieldNames).catch((err) => {
            showToast(err instanceof Error ? err.message : t('toast.cardUpdateFailed'));
          });
        }, 450);
        noteSaveTimersRef.current.set(nextCard.id, timer);
      }
    }
  };

  const deleteDeckSubtree = async (deckId: string) => {
    const snapshot = decksRef.current;
    setDecks((prev) => {
      const toRemove = new Set<string>([deckId]);
      let changed = true;
      while (changed) {
        changed = false;
        for (const d of prev) {
          if (d.parentId && toRemove.has(d.parentId) && !toRemove.has(d.id)) {
            toRemove.add(d.id);
            changed = true;
          }
        }
      }
      return prev.filter((d) => !toRemove.has(d.id));
    });
    if (editingDeck && editingDeck.id === deckId) {
      setEditingDeck(null);
    }

    try {
      await deleteDeckApi(deckId);
      showToast(t('toast.deckDeleted'));
    } catch (err) {
      setDecks(snapshot);
      showToast(err instanceof Error ? err.message : t('toast.deckDeleteFailed'));
    }
  };

  const requestDeleteDeck = (deck: DeckNode) => {
    const hasKids = decks.some((d) => d.parentId === deck.id);
    setConfirmState({
      title: t('confirm.deleteDeckTitle', { title: deck.title }),
      description: hasKids
        ? t('confirm.deleteDeckWithKids')
        : t('confirm.deleteDeckSingle'),
      confirmLabel: t('confirm.deleteDeckButton'),
      danger: true,
      onConfirm: () => {
        void deleteDeckSubtree(deck.id);
      },
    });
  };

  const handleSaveCardsToDeck = async (deckId: string, cards: Flashcard[]) => {
    const target = decksRef.current.find((d) => d.id === deckId);
    if (!target) return;

    const incomingFields = resolveFieldNames(cards);
    const mergedFields =
      target.cards.length === 0 && (!target.fieldNames || target.fieldNames.length <= 2)
        ? incomingFields
        : Array.from(
            new Set([
              ...resolveFieldNames(target.cards, target.fieldNames),
              ...incomingFields,
            ])
          );
    const freshCards = cards.map((c) => ({
      ...c,
      id: crypto.randomUUID(),
      fieldNames: mergedFields,
    }));
    const mergedCards = [...target.cards, ...freshCards];
    const fieldNamesUpdated =
      JSON.stringify(mergedFields) !== JSON.stringify(target.fieldNames ?? []);

    const nextTarget: DeckNode = {
      ...target,
      cards: mergedCards,
      cardCount: mergedCards.length,
      fieldNames: mergedFields,
      updatedAt: t('common.justNow'),
    };

    setDecks((prev) => prev.map((d) => (d.id === deckId ? nextTarget : d)));

    try {
      if (fieldNamesUpdated) {
        await updateDeckApi(nextTarget);
      }
      await replaceDeckCardsApi(deckId, mergedCards, mergedFields);
      showToast(t('toast.cardsSavedToDeck', { cards: fc(cards.length, 'cards'), title: target.title }));
    } catch (err) {
      setDecks((prev) => prev.map((d) => (d.id === target.id ? target : d)));
      showToast(err instanceof Error ? err.message : t('toast.cardsSaveFailed'));
    }
  };

  const handleCreateAndSave = async (
    title: string,
    parentId: string | null,
    cards: Flashcard[]
  ) => {
    const fieldNames = resolveFieldNames(cards);
    const freshCards = cards.map((c) => ({
      ...c,
      id: crypto.randomUUID(),
      fieldNames,
    }));
    const chosenStyle = styles.find((s) => s.id === selectedStyleId);

    const newDeck: DeckNode = {
      id: crypto.randomUUID(),
      parentId,
      title,
      cardCount: freshCards.length,
      styleId: selectedStyleId || '',
      updatedAt: t('common.justNow'),
      cards: freshCards,
      fieldNames,
      css: chosenStyle?.cssSnippet || '',
      templates: [],
    };

    setDecks((prev) => [newDeck, ...prev]);

    try {
      await createDeckApi(newDeck);
      await replaceDeckCardsApi(newDeck.id, freshCards, fieldNames);
      showToast(t('toast.deckCreatedWithCards', { title, cards: fc(freshCards.length, 'cards') }));
    } catch (err) {
      setDecks((prev) => prev.filter((d) => d.id !== newDeck.id));
      showToast(err instanceof Error ? err.message : t('toast.deckCreateFailed'));
    }
  };

  const deleteChatConfirmed = (chatId: string) => {
    setChats((prev) => {
      const next = prev.filter((c) => c.id !== chatId);
      if (next.length === 0) {
        const fresh = createFreshChat();
        setActiveChatId(fresh.id);
        return [fresh];
      }
      if (activeChatId === chatId) {
        setActiveChatId(next[0].id);
      }
      return next;
    });
    showToast(t('toast.chatDeleted'));
  };

  const requestDeleteChat = (chat: ChatSession) => {
    setConfirmState({
      title: t('confirm.deleteChatTitle'),
      description: t('confirm.deleteChatDesc', { title: chat.title }),
      confirmLabel: t('confirm.deleteChatButton'),
      danger: true,
      onConfirm: () => deleteChatConfirmed(chat.id),
    });
  };

  const handleCreateStyle = async (input: Omit<CardStyle, 'id'>) => {
    const created: CardStyle = {
      ...input,
      id: crypto.randomUUID(),
    };
    setStyles((prev) => [...prev, created]);
    setSelectedStyleId(created.id);

    try {
      const saved = await createStyleApi(created);
      setStyles((prev) => prev.map((s) => (s.id === saved.id ? saved : s)));
      showToast(t('toast.styleCreated', { name: saved.name }));
    } catch (err) {
      setStyles((prev) => prev.filter((s) => s.id !== created.id));
      showToast(err instanceof Error ? err.message : t('toast.styleCreateFailed'));
    }
  };

  const handleUpdateStyle = async (updated: CardStyle) => {
    const prevStyles = styles;
    setStyles((prev) => prev.map((s) => (s.id === updated.id ? updated : s)));
    setDecks((prev) =>
      prev.map((d) => (d.styleId === updated.id ? { ...d, css: updated.cssSnippet } : d))
    );
    try {
      const saved = await updateStyleApi(updated);
      setStyles((prev) => prev.map((s) => (s.id === saved.id ? saved : s)));
      setDecks((prev) =>
        prev.map((d) => (d.styleId === saved.id ? { ...d, css: saved.cssSnippet } : d))
      );
      showToast(t('toast.styleUpdated', { name: saved.name }));
    } catch (err) {
      setStyles(prevStyles);
      showToast(err instanceof Error ? err.message : t('toast.styleUpdateFailed'));
    }
  };

  const handleUploadStyleBackground = async (
    styleId: string,
    file: File
  ): Promise<CardStyle | null> => {
    try {
      const res = await uploadStyleBackgroundApi(styleId, file);
      const existingIdx = styles.findIndex((s) => s.id === styleId);
      const mapped = mapBackendStyle(res.style, existingIdx >= 0 ? existingIdx : 0);
      setStyles((prev) => prev.map((s) => (s.id === styleId ? mapped : s)));
      setDecks((prev) =>
        prev.map((d) => (d.styleId === styleId ? { ...d, css: mapped.cssSnippet } : d))
      );
      setEditingDeck((prev) =>
        prev && prev.styleId === styleId ? { ...prev, css: mapped.cssSnippet } : prev
      );
      showToast(t('toast.styleBgUpdated'));
      return mapped;
    } catch (err) {
      showToast(err instanceof Error ? err.message : t('toast.styleBgUploadFailed'));
      return null;
    }
  };

  const handleRemoveStyleBackground = async (styleId: string): Promise<CardStyle | null> => {
    try {
      const res = await deleteStyleBackgroundApi(styleId);
      const existingIdx = styles.findIndex((s) => s.id === styleId);
      const mapped = mapBackendStyle(res.style, existingIdx >= 0 ? existingIdx : 0);
      setStyles((prev) => prev.map((s) => (s.id === styleId ? mapped : s)));
      setDecks((prev) =>
        prev.map((d) => (d.styleId === styleId ? { ...d, css: mapped.cssSnippet } : d))
      );
      setEditingDeck((prev) =>
        prev && prev.styleId === styleId ? { ...prev, css: mapped.cssSnippet } : prev
      );
      showToast(t('toast.styleBgRemoved'));
      return mapped;
    } catch (err) {
      showToast(err instanceof Error ? err.message : t('toast.styleBgRemoveFailed'));
      return null;
    }
  };

  const requestDeleteStyle = (styleId: string) => {
    const target = styles.find((s) => s.id === styleId);
    if (!target) return;
    setConfirmState({
      title: t('confirm.deleteStyleTitle', { name: target.name }),
      description: t('confirm.deleteStyleDesc'),
      confirmLabel: t('confirm.deleteStyleButton'),
      danger: true,
      onConfirm: () => {
        const remaining = styles.filter((s) => s.id !== styleId);
        const fallbackId = remaining[0]?.id ?? '';
        setStyles(remaining);
        if (selectedStyleId === styleId) {
          setSelectedStyleId(fallbackId);
        }
        setDecks((prev) =>
          prev.map((d) => (d.styleId === styleId ? { ...d, styleId: fallbackId } : d))
        );
        deleteStyleApi(styleId)
          .then(() => showToast(t('toast.styleDeleted', { name: target.name })))
          .catch((err) =>
            showToast(err instanceof Error ? err.message : t('toast.styleDeleteFailed'))
          );
      },
    });
  };

  const handleExportDeck = async (deck: DeckNode, includeSubtree = true) => {
    try {
      showToast(t('toast.exportPreparing', { title: deck.title }));
      const blob = await exportDeckApkgApi(deck, decksRef.current, styles, includeSubtree);
      const url = URL.createObjectURL(blob);
      const link = document.createElement('a');
      link.href = url;
      link.download = `${deck.title || 'deck'}.apkg`;
      document.body.appendChild(link);
      link.click();
      link.remove();
      URL.revokeObjectURL(url);
      showToast(t('toast.exportDone', { title: deck.title }));
    } catch (err) {
      showToast(err instanceof Error ? err.message : t('toast.exportFailed'));
    }
  };

  const handleExportBackup = () => {
    const payload = {
      exportedAt: new Date().toISOString(),
      version: 1,
      userEmail: userEmail || null,
      decks,
      styles,
      chats,
    };
    const blob = new Blob([JSON.stringify(payload, null, 2)], {
      type: 'application/json',
    });
    const url = URL.createObjectURL(blob);
    const dateStamp = new Date().toISOString().slice(0, 10);
    const link = document.createElement('a');
    link.href = url;
    link.download = `anki-ai-workspace-backup-${dateStamp}.json`;
    document.body.appendChild(link);
    link.click();
    link.remove();
    URL.revokeObjectURL(url);
    showToast(t('settings.backupDone'));
  };

  const handleClearCache = () => {
    try {
      const keysToRemove: string[] = [];
      for (let i = 0; i < localStorage.length; i += 1) {
        const key = localStorage.key(i);
        if (
          key &&
          (key.startsWith(CHATS_STORAGE_PREFIX) || key.startsWith(SELECTED_STYLE_PREFIX))
        ) {
          keysToRemove.push(key);
        }
      }
      for (const key of keysToRemove) {
        localStorage.removeItem(key);
      }
    } catch {
      // ignore storage errors
    }
    const fresh = createFreshChat();
    setChats([fresh]);
    setActiveChatId(fresh.id);
    showToast(t('settings.clearCacheDone'));
  };

  if (standaloneLegalDoc) {
    return (
      <LegalModal
        doc={standaloneLegalDoc}
        mode="page"
        onChangeDoc={(next) => {
          setStandaloneLegalDoc(next);
          window.history.pushState(null, '', `/${next}`);
        }}
        onClose={() => {
          setStandaloneLegalDoc(null);
          window.history.pushState(null, '', '/');
        }}
      />
    );
  }

  if (screen === 'checking') {
    return (
      <div className="h-[100dvh] w-full flex items-center justify-center bg-[#F9F9F7] dark:bg-[#131314] text-[#71717A] dark:text-[#8E929B] text-sm">
        {t('app.loading')}
      </div>
    );
  }

  const appSurface =
    screen === 'login' ? (
      <LoginScreen
        isDark={isDark}
        onToggleTheme={() => setIsDark((v) => !v)}
        initialError={authNotice}
        initialMode={loginInitialMode}
        onLogin={handleAuthSubmit}
        onResendConfirmation={resendConfirmationEmail}
        onRequestPasswordReset={requestPasswordReset}
        onCompletePasswordReset={handleCompletePasswordReset}
        onOpenLegal={(doc) => setLegalModalDoc(doc)}
      />
    ) : (
      <div className="relative flex h-full w-full overflow-hidden bg-[#F9F9F7] dark:bg-[#131314] text-[#18181B] dark:text-[#E8EAED]">
        <Sidebar
          isOpen={sidebarOpen}
          onClose={() => setSidebarOpen(false)}
          decks={decks}
          selectedDeckId={editingDeck?.id ?? null}
          onSelectDeck={(deck) => {
            setEditingDeck(deck);
            if (window.innerWidth < 1024) setSidebarOpen(false);
          }}
          chats={chats}
          activeChatId={activeChat.id}
          onSelectChat={(id) => {
            setActiveChatId(id);
            if (window.innerWidth < 1024) setSidebarOpen(false);
          }}
          onRequestDeleteChat={requestDeleteChat}
          onNewChat={handleNewChat}
          onCreateDeck={(parentId) => {
            setCreateDeckModal({ parentId });
          }}
          onRequestDeleteDeck={requestDeleteDeck}
          onExportDeck={(deck) => {
            void handleExportDeck(deck, true);
          }}
          onOpenAccountSettings={() => {
            setAccountSettingsTab('profile');
            setAccountSettingsOpen(true);
            void refreshBillingStatus();
            if (window.innerWidth < 1024) setSidebarOpen(false);
          }}
          userEmail={userEmail}
        />

        <ChatWorkspace
          isDark={isDark}
          sidebarOpen={sidebarOpen}
          onOpenSidebar={() => setSidebarOpen(true)}
          chats={chats}
          activeChat={activeChat}
          onSelectChat={(id) => setActiveChatId(id)}
          styles={styles}
          selectedStyleId={selectedStyleId}
          onSelectStyle={(id) => {
            setSelectedStyleId(id);
            const s = styles.find((st) => st.id === id);
            showToast(s ? t('toast.styleSelected', { name: s.name }) : t('toast.styleSelectedAuto'));
          }}
          brainMode={brainMode}
          onChangeBrainMode={(m) => setBrainMode(m)}
          decks={decks}
          targetDeckId={targetDeckId || decks[0]?.id || ''}
          onSelectTargetDeck={(id) => setTargetDeckId(id)}
          targetStyleId={targetStyleId || selectedStyleId || styles[0]?.id || ''}
          onSelectTargetStyle={(id) => setTargetStyleId(id)}
          onApplyStyleProposal={(msgId, prop) => {
            void handleApplyStyleProposal(msgId, prop);
          }}
          onRollbackStyleProposal={(msgId, styleId, verId) => {
            void handleRollbackStyleProposal(msgId, styleId, verId);
          }}
          onApplyDeckProposal={(msgId, prop) => {
            void handleApplyDeckProposal(msgId, prop);
          }}
          onRollbackDeckProposal={(msgId, deckId, verId) => {
            void handleRollbackDeckProposal(msgId, deckId, verId);
          }}
          busyProposalIds={busyProposalIds}
          onOpenStylesModal={() => setStylesOpen(true)}
          onOpenProcessDrawer={() => setProcessOpen(true)}
          onOpenPreview={(cards, index = 0, modelCss, fieldNames, templates) =>
            setPreviewState({ cards, index, modelCss, fieldNames, templates })
          }
          onOpenSaveModal={(cards) => setCardsToSave(cards)}
          onSendMessage={(text, attachmentName, file) => {
            void handleSendMessage(text, attachmentName, file);
          }}
          onCancelGeneration={() => {
            void handleCancelGeneration();
          }}
          onRetryMessage={(prompt, attachmentName) => {
            void handleSendMessage(prompt, attachmentName);
          }}
          onNotify={showToast}
          isGenerating={isGenerating}
          generatingChatId={generatingChatId}
          activeModel={activeModel}
          generationElapsedMs={generationElapsedMs}
          liveThoughts={liveThoughts}
          modelChain={modelChain}
          maxUploadBytes={billingStatus?.maxUploadBytes}
          onOpenBilling={() => {
            setAccountSettingsTab('billing');
            setAccountSettingsOpen(true);
            void refreshBillingStatus();
          }}
        />
      </div>
    );

  return (
    <div className="h-[100dvh] w-full flex flex-col overflow-hidden bg-[#ECECE8] dark:bg-[#0B0B0D] text-[#18181B] dark:text-[#E8EAED]">
      {SHOW_DEMO_BAR && null}

      <div className="flex-1 min-h-0 flex">
        <div className="flex-1 h-full min-w-0 flex flex-col">{appSurface}</div>
      </div>

      <DeckEditorModal
        key={editingDeck?.id ?? 'none'}
        isDark={isDark}
        deck={editingDeck}
        allDecks={decks}
        styles={styles}
        onClose={() => setEditingDeck(null)}
        onUpdateDeck={handleUpdateDeck}
        onRequestDeleteDeck={requestDeleteDeck}
        onUploadStyleBackground={handleUploadStyleBackground}
        onRemoveStyleBackground={handleRemoveStyleBackground}
        onExportDeck={(deck, includeSubtree) => {
          void handleExportDeck(deck, includeSubtree);
        }}
        onPreviewCards={(cards, index = 0, modelCss, fieldNames, templates, frontHtml, backHtml) =>
          setPreviewState({ cards, index, modelCss, fieldNames, templates, frontHtml, backHtml })
        }
        onEditWithAi={(deck) => {
          setBrainMode('deck');
          setTargetDeckId(deck.id);
          showToast(t('toast.aiDeckMode', { title: deck.title }));
        }}
      />

      <SaveDeckModal
        cards={cardsToSave}
        decks={decks}
        onClose={() => setCardsToSave(null)}
        onSaveToDeck={(deckId, cards) => {
          void handleSaveCardsToDeck(deckId, cards);
        }}
        onCreateAndSave={(title, parentId, cards) => {
          void handleCreateAndSave(title, parentId, cards);
        }}
      />

      <PreviewModal
        isDark={isDark}
        cards={previewState?.cards ?? null}
        initialIndex={previewState?.index ?? 0}
        modelCss={previewState?.modelCss}
        fieldNames={previewState?.fieldNames}
        templates={previewState?.templates}
        frontHtml={previewState?.frontHtml}
        backHtml={previewState?.backHtml}
        onClose={() => setPreviewState(null)}
      />

      <StylesModal
        isDark={isDark}
        open={stylesOpen}
        styles={styles}
        selectedStyleId={selectedStyleId}
        onSelectStyle={(id) => {
          setSelectedStyleId(id);
          const s = styles.find((st) => st.id === id);
          if (s) showToast(t('toast.styleChosen', { name: s.name }));
        }}
        onCreateStyle={(input) => {
          void handleCreateStyle(input);
        }}
        onUpdateStyle={(updated) => {
          void handleUpdateStyle(updated);
        }}
        onUploadStyleBackground={handleUploadStyleBackground}
        onRemoveStyleBackground={handleRemoveStyleBackground}
        onDeleteStyle={requestDeleteStyle}
        onEditWithAi={(style) => {
          setBrainMode('style');
          setTargetStyleId(style.id);
          showToast(t('toast.aiStyleMode', { name: style.name }));
        }}
        onClose={() => setStylesOpen(false)}
      />

      <ProcessDrawer
        open={processOpen}
        onClose={() => setProcessOpen(false)}
        isGenerating={isGenerating}
        onCancelGeneration={() => {
          void handleCancelGeneration();
        }}
        events={processEvents}
        modelChain={modelChain}
        activeModel={activeModel}
        activeBrainMode={brainMode}
        elapsedMs={generationElapsedMs}
        isCustomChain={isCustomChain}
        savingChain={savingChain}
        modeChains={modeChains}
        availableModels={availableModels}
        providers={providers}
        loadingAvailableModels={loadingAvailableModels}
        onRefreshAvailableModels={(force) => {
          void loadAvailableModels(Boolean(force));
        }}
        onUpdateModelChain={(models, mode) => {
          void handleUpdateModelChain(models, mode);
        }}
        onResetModelChain={(mode) => {
          void handleResetModelChain(mode);
        }}
      />

      <AccountSettingsModal
        open={accountSettingsOpen}
        initialTab={accountSettingsTab}
        onClose={() => setAccountSettingsOpen(false)}
        isDark={isDark}
        onSetTheme={(dark) => setIsDark(dark)}
        styles={styles}
        selectedStyleId={selectedStyleId}
        onSelectStyle={(id) => {
          setSelectedStyleId(id);
          const s = styles.find((st) => st.id === id);
          if (s) showToast(t('toast.defaultStyleSet', { name: s.name }));
        }}
        totalDecks={decks.length}
        totalCards={decks.reduce((acc, d) => acc + d.cardCount, 0)}
        userEmail={userEmail}
        userDisplayName={userDisplayName}
        onUpdateDisplayName={handleUpdateDisplayName}
        onLogout={() => {
          setBillingStatus(null);
          void handleLogout();
        }}
        onNotify={showToast}
        billingStatus={billingStatus}
        onRefreshBilling={refreshBillingStatus}
        onCheckoutPatreon={handleCheckoutPatreon}
        onSyncPatreon={handleSyncPatreon}
        onCheckoutTelegram={handleCheckoutTelegram}
        onCancelSubscription={handleCancelSubscription}
        onExportBackup={handleExportBackup}
        onClearCache={handleClearCache}
        onOpenLegal={(doc) => setLegalModalDoc(doc)}
      />

      <LegalModal
        doc={legalModalDoc}
        mode="modal"
        onChangeDoc={setLegalModalDoc}
        onClose={() => setLegalModalDoc(null)}
      />

      <ConfirmModal
        open={Boolean(confirmState)}
        title={confirmState?.title ?? ''}
        description={confirmState?.description ?? ''}
        confirmLabel={confirmState?.confirmLabel}
        danger={confirmState?.danger}
        onConfirm={() => confirmState?.onConfirm()}
        onCancel={() => setConfirmState(null)}
      />

      <CreateDeckModal
        open={Boolean(createDeckModal)}
        initialParentId={createDeckModal?.parentId ?? null}
        decks={decks}
        onClose={() => setCreateDeckModal(null)}
        onCreate={handleCreateDeck}
      />

      {toast && (
        <div
          role="status"
          className="fixed bottom-20 sm:bottom-6 left-4 right-4 sm:left-auto sm:right-6 z-50 px-4 py-2.5 text-xs font-medium text-center sm:text-left bg-[#18181B] dark:bg-[#E8EAED] text-white dark:text-[#131314] rounded-xl shadow-lg"
        >
          {toast}
        </div>
      )}
    </div>
  );
}
