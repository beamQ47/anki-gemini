import { useEffect, useState } from 'react';
import {
  Check,
  CreditCard,
  Database,
  Download,
  ExternalLink,
  FileText,
  LogOut,
  MessageCircle,
  Moon,
  RefreshCw,
  ShieldCheck,
  SlidersHorizontal,
  Sparkles,
  Sun,
  User,
  X,
} from 'lucide-react';
import type { BillingStatus } from '../lib/api';
import type { CardStyle } from './types';
import { useI18n, type TranslationKey } from '../lib/i18n';
import { LanguageSwitcher } from './LanguageSwitcher';
import type { LegalDocType } from './LegalModal';

export type SettingsTab = 'profile' | 'billing' | 'appearance' | 'data';

interface AccountSettingsModalProps {
  open: boolean;
  initialTab?: SettingsTab;
  onClose: () => void;
  isDark: boolean;
  onSetTheme: (dark: boolean) => void;
  styles: CardStyle[];
  selectedStyleId: string;
  onSelectStyle: (id: string) => void;
  totalDecks: number;
  totalCards: number;
  userEmail?: string;
  userDisplayName?: string;
  onUpdateDisplayName?: (name: string) => Promise<void>;
  onLogout?: () => void;
  onNotify: (msg: string) => void;
  billingStatus?: BillingStatus | null;
  onRefreshBilling?: () => Promise<void>;
  onCheckoutPatreon?: (cycle: 'monthly' | 'yearly') => Promise<void>;
  onSyncPatreon?: () => Promise<void>;
  onCheckoutTelegram?: () => Promise<void>;
  onCancelSubscription?: () => Promise<void>;
  onExportBackup?: () => void;
  onClearCache?: () => void;
  onOpenLegal?: (doc: LegalDocType) => void;
}

const NAV_TABS: { id: SettingsTab; labelKey: TranslationKey; icon: typeof User }[] = [
  { id: 'profile', labelKey: 'settings.tab.profile', icon: User },
  { id: 'billing', labelKey: 'settings.tab.billing', icon: CreditCard },
  { id: 'appearance', labelKey: 'settings.tab.appearance', icon: SlidersHorizontal },
  { id: 'data', labelKey: 'settings.tab.data', icon: Database },
];

export function AccountSettingsModal({
  open,
  initialTab,
  onClose,
  isDark,
  onSetTheme,
  styles,
  selectedStyleId,
  onSelectStyle,
  totalDecks,
  totalCards,
  userEmail = '',
  userDisplayName = '',
  onUpdateDisplayName,
  onLogout,
  onNotify,
  billingStatus,
  onRefreshBilling,
  onCheckoutPatreon,
  onSyncPatreon,
  onCheckoutTelegram,
  onCancelSubscription,
  onExportBackup,
  onClearCache,
  onOpenLegal,
}: AccountSettingsModalProps) {
  const { lang, t, fc } = useI18n();
  const [tab, setTab] = useState<SettingsTab>(initialTab ?? 'profile');
  const defaultName = userDisplayName?.trim() || (userEmail ? userEmail.split('@')[0] : t('common.user'));
  const [displayName, setDisplayName] = useState(defaultName);
  const [savingName, setSavingName] = useState(false);
  const [billingCycle, setBillingCycle] = useState<'monthly' | 'yearly'>('monthly');
  const [busyAction, setBusyAction] = useState<
    'patreon' | 'sync' | 'telegram' | 'cancel' | 'refresh' | null
  >(null);

  useEffect(() => {
    setDisplayName(userDisplayName?.trim() || (userEmail ? userEmail.split('@')[0] : t('common.user')));
  }, [userDisplayName, userEmail, open, t]);

  useEffect(() => {
    if (open && initialTab) {
      setTab(initialTab);
    }
  }, [open, initialTab]);

  if (!open) return null;

  const plan: 'free' | 'pro' = billingStatus?.plan === 'pro' ? 'pro' : 'free';
  const initials = userEmail.trim() ? userEmail.trim().slice(0, 2).toUpperCase() : '?';
  const generationsUsed = billingStatus?.generationsUsed ?? 0;
  const generationsLimit = billingStatus?.generationsLimit ?? (plan === 'pro' ? 500 : 30);
  const maxUploadMb = billingStatus?.maxUploadMb ?? (plan === 'pro' ? 25 : 8);
  const usagePct = Math.min(100, Math.round((generationsUsed / Math.max(1, generationsLimit)) * 100));

  const formatDate = (iso: string | null | undefined) => {
    if (!iso) return '—';
    const d = new Date(iso);
    if (Number.isNaN(d.getTime())) return '—';
    return new Intl.DateTimeFormat(lang === 'en' ? 'en-US' : 'uk-UA', {
      day: 'numeric',
      month: 'long',
    }).format(d);
  };

  const resetDateText = formatDate(billingStatus?.resetAt);
  const periodEndText = formatDate(billingStatus?.currentPeriodEnd);
  const providers = billingStatus?.providers;
  const patreonAvailable = Boolean(providers?.patreonEnabled);
  const patreonConnected = Boolean(providers?.patreonConnected);
  const patreonCampaignUrl = providers?.patreonCampaignUrl || null;
  const starsAvailable = Boolean(providers?.telegramStarsEnabled);
  const telegramConnected = Boolean(providers?.telegramConnected);
  const starsAmount = providers?.starsAmount ?? 250;
  const connectedBadgeClass =
    'inline-flex items-center gap-1 px-2 py-0.5 text-[10.5px] font-medium rounded-full bg-emerald-500/12 text-emerald-700 dark:text-emerald-400';
  const priceMonthly = providers?.priceMonthlyUsd ?? 4.99;
  const priceYearly = providers?.priceYearlyUsd ?? 44.99;

  const providerLabel =
    billingStatus?.provider === 'patreon'
      ? t('settings.providerPatreon')
      : billingStatus?.provider === 'telegram_stars'
        ? t('settings.providerTelegram')
        : t('settings.providerManual');

  return (
    <div
      className="fixed inset-0 z-50 flex items-center justify-center p-4 bg-black/55 backdrop-blur-xs"
      onClick={onClose}
    >
      <div
        onClick={(e) => e.stopPropagation()}
        className="w-full max-w-3xl max-h-[88dvh] flex flex-col bg-[#F9F9F7] dark:bg-[#191A1D] border border-black/[0.08] dark:border-white/[0.08] rounded-2xl shadow-2xl overflow-hidden"
      >
        {/* Header */}
        <div className="px-6 py-4 border-b border-black/[0.07] dark:border-white/[0.07] flex items-center justify-between gap-4 shrink-0">
          <div>
            <h2 className="text-base font-semibold text-[#18181B] dark:text-[#F1F3F4]">
              {t('settings.title')}
            </h2>
            <p className="text-xs text-[#71717A] dark:text-[#8E929B]">
              {t('settings.planSubtitle', {
                email: userEmail || t('common.notSignedIn'),
                plan: plan === 'pro' ? 'Pro' : 'Free',
              })}
            </p>
          </div>
          <button
            type="button"
            onClick={onClose}
            aria-label={t('settings.closeAria')}
            className="p-1.5 text-[#71717A] hover:text-[#18181B] dark:hover:text-white rounded-lg hover:bg-black/[0.05] dark:hover:bg-white/[0.07] transition-colors"
          >
            <X className="w-4 h-4" aria-hidden="true" />
          </button>
        </div>

        {/* 2-column settings body */}
        <div className="flex-1 min-h-0 flex flex-col sm:flex-row overflow-hidden">
          {/* Left vertical navigation */}
          <nav
            aria-label={t('settings.navAria')}
            className="sm:w-52 shrink-0 p-3 border-b sm:border-b-0 sm:border-r border-black/[0.07] dark:border-white/[0.07] flex sm:flex-col gap-1 overflow-x-auto"
          >
            {NAV_TABS.map((item) => {
              const Icon = item.icon;
              const active = tab === item.id;
              return (
                <button
                  key={item.id}
                  type="button"
                  onClick={() => setTab(item.id)}
                  className={`flex items-center gap-2.5 px-3 py-2 text-xs font-medium rounded-xl transition-colors whitespace-nowrap ${
                    active
                      ? 'bg-black/[0.06] dark:bg-white/[0.09] text-[#18181B] dark:text-white'
                      : 'text-[#52525B] dark:text-[#9AA0A6] hover:bg-black/[0.03] dark:hover:bg-white/[0.05] hover:text-[#18181B] dark:hover:text-white'
                  }`}
                >
                  <Icon className="w-4 h-4 shrink-0" aria-hidden="true" />
                  <span>{t(item.labelKey)}</span>
                </button>
              );
            })}
          </nav>

          {/* Right pane */}
          <div className="flex-1 overflow-y-auto overscroll-contain p-6 space-y-6">
            {tab === 'profile' && (
              <div className="space-y-6">
                <div className="flex items-center gap-4">
                  <div className="w-12 h-12 rounded-full bg-[#2563EB]/15 dark:bg-[#8AB4F8]/15 text-[#2563EB] dark:text-[#8AB4F8] text-base font-semibold flex items-center justify-center shrink-0">
                    {initials}
                  </div>
                  <div className="min-w-0">
                    <div className="text-sm font-semibold text-[#18181B] dark:text-[#F1F3F4]">
                      {displayName || t('common.user')}
                    </div>
                    <div className="text-xs text-[#71717A] dark:text-[#8E929B]">
                      {t('settings.syncedWithSupabase', {
                        email: userEmail || t('common.notSignedIn'),
                      })}
                    </div>
                  </div>
                </div>

                <div className="space-y-4 pt-4 border-t border-black/[0.07] dark:border-white/[0.07]">
                  <div className="space-y-1.5">
                    <label
                      htmlFor="settings-display-name"
                      className="text-xs font-medium text-[#52525B] dark:text-[#9AA0A6]"
                    >
                      {t('settings.displayNameLabel')}
                    </label>
                    <div className="flex items-center gap-2">
                      <input
                        id="settings-display-name"
                        type="text"
                        value={displayName}
                        onChange={(e) => setDisplayName(e.target.value)}
                        className="flex-1 px-3 py-2 text-sm bg-white dark:bg-[#202126] border border-black/[0.08] dark:border-white/[0.08] rounded-xl text-[#18181B] dark:text-[#F1F3F4] focus:outline-none focus:border-[#2563EB]"
                      />
                      <button
                        type="button"
                        disabled={savingName}
                        onClick={async () => {
                          if (!onUpdateDisplayName) {
                            onNotify(t('settings.profileUpdated'));
                            return;
                          }
                          setSavingName(true);
                          try {
                            await onUpdateDisplayName(displayName.trim());
                            onNotify(t('settings.profileUpdated'));
                          } catch (err) {
                            onNotify(err instanceof Error ? err.message : t('settings.profileUpdateFailed'));
                          } finally {
                            setSavingName(false);
                          }
                        }}
                        className="px-4 py-2 text-xs font-semibold text-white bg-[#18181B] dark:bg-[#E8EAED] dark:text-[#131314] hover:bg-[#2563EB] dark:hover:bg-white rounded-xl transition-colors whitespace-nowrap disabled:opacity-60"
                      >
                        {savingName ? t('common.saving') : t('common.save')}
                      </button>
                    </div>
                  </div>

                  <div className="space-y-1.5">
                    <label className="text-xs font-medium text-[#52525B] dark:text-[#9AA0A6]">
                      {t('settings.emailLabel')}
                    </label>
                    <input
                      type="email"
                      readOnly
                      value={userEmail || ''}
                      className="w-full px-3 py-2 text-sm bg-black/[0.03] dark:bg-white/[0.03] border border-black/[0.07] dark:border-white/[0.07] rounded-xl text-[#71717A] dark:text-[#8E929B] cursor-not-allowed"
                    />
                  </div>
                </div>

                <div className="pt-4 border-t border-black/[0.07] dark:border-white/[0.07] flex flex-wrap items-center justify-between gap-3">
                  <div>
                    <div className="text-sm font-medium text-[#18181B] dark:text-[#F1F3F4]">
                      {t('settings.sessionTitle')}
                    </div>
                    <div className="text-xs text-[#71717A] dark:text-[#8E929B]">
                      {t('settings.sessionSubtitle')}
                    </div>
                  </div>

                  <button
                    type="button"
                    onClick={() => {
                      onLogout?.();
                      onNotify(t('settings.loggedOut'));
                      onClose();
                    }}
                    className="inline-flex items-center gap-1.5 px-3.5 py-2 text-xs font-medium text-red-600 dark:text-red-400 bg-red-500/10 hover:bg-red-500/15 rounded-xl transition-colors whitespace-nowrap"
                  >
                    <LogOut className="w-3.5 h-3.5" aria-hidden="true" />
                    <span>{t('settings.logout')}</span>
                  </button>
                </div>
              </div>
            )}

            {tab === 'billing' && (
              <div className="space-y-6">
                {/* Usage summary */}
                <div className="space-y-3">
                  <div className="flex flex-wrap items-center justify-between gap-2">
                    <h3 className="text-sm font-semibold text-[#18181B] dark:text-[#F1F3F4]">
                      {t('settings.usageTitle')}
                    </h3>
                    <div className="flex items-center gap-2.5">
                      <span className="text-xs text-[#71717A] dark:text-[#8E929B] tabular-nums">
                        {t('settings.usageReset', { date: resetDateText })}
                      </span>
                      {onRefreshBilling && (
                        <button
                          type="button"
                          disabled={busyAction !== null}
                          onClick={async () => {
                            setBusyAction('refresh');
                            try {
                              await onRefreshBilling();
                            } finally {
                              setBusyAction(null);
                            }
                          }}
                          title={t('settings.refreshStatus')}
                          aria-label={t('settings.refreshStatus')}
                          className="p-1 text-[#71717A] hover:text-[#18181B] dark:hover:text-white rounded-md hover:bg-black/[0.05] dark:hover:bg-white/[0.07] transition-colors disabled:opacity-50"
                        >
                          <RefreshCw
                            className={`w-3.5 h-3.5 ${busyAction === 'refresh' ? 'animate-spin' : ''}`}
                            aria-hidden="true"
                          />
                        </button>
                      )}
                    </div>
                  </div>

                  <div className="p-4 rounded-xl bg-white dark:bg-[#202126] border border-black/[0.07] dark:border-white/[0.07] space-y-3">
                    <div className="flex items-center justify-between text-xs">
                      <span className="text-[#52525B] dark:text-[#B0B5BE]">
                        {t('settings.monthlyGenerations')}
                      </span>
                      <span className="font-mono font-medium text-[#18181B] dark:text-[#F1F3F4] tabular-nums">
                        {generationsUsed} / {generationsLimit}
                      </span>
                    </div>
                    <div className="h-1.5 rounded-full bg-black/[0.07] dark:bg-white/[0.08] overflow-hidden">
                      <div
                        style={{ width: `${usagePct}%` }}
                        className="h-full rounded-full bg-[#2563EB] dark:bg-[#8AB4F8] transition-all duration-300"
                      />
                    </div>
                    <div className="flex flex-wrap items-center gap-x-3 gap-y-1 text-[11px] text-[#71717A] dark:text-[#8E929B] tabular-nums">
                      <span>{t('settings.decksCount', { count: totalDecks })}</span>
                      <span aria-hidden="true">·</span>
                      <span>{t('settings.cardsCount', { count: totalCards })}</span>
                      <span aria-hidden="true">·</span>
                      <span>{t('settings.maxPdf', { size: t('common.mb', { n: maxUploadMb }) })}</span>
                    </div>

                    {(patreonConnected || telegramConnected) && (
                      <div className="flex flex-wrap items-center gap-1.5 pt-1">
                        {patreonConnected && (
                          <span className={connectedBadgeClass}>
                            <Check className="w-3 h-3 shrink-0" aria-hidden="true" />
                            <span>{t('settings.patreonConnectedBadge')}</span>
                          </span>
                        )}
                        {telegramConnected && (
                          <span className={connectedBadgeClass}>
                            <Check className="w-3 h-3 shrink-0" aria-hidden="true" />
                            <span>{t('settings.telegramConnectedBadge')}</span>
                          </span>
                        )}
                      </div>
                    )}

                    {plan === 'pro' && (
                      <div className="pt-2.5 mt-1 border-t border-black/[0.06] dark:border-white/[0.07] flex flex-wrap items-center justify-between gap-2 text-xs">
                        <div className="space-y-0.5">
                          <div className="flex items-center gap-2 font-medium text-[#18181B] dark:text-[#F1F3F4]">
                            <Sparkles className="w-3.5 h-3.5 text-[#2563EB] dark:text-[#8AB4F8]" aria-hidden="true" />
                            <span>{t('settings.activeVia', { provider: providerLabel })}</span>
                            {billingStatus?.cancelAtPeriodEnd && (
                              <span className="px-2 py-0.5 text-[10px] font-semibold rounded-full bg-amber-500/15 text-amber-600 dark:text-amber-400">
                                {t('settings.canceledNotice')}
                              </span>
                            )}
                          </div>
                          <div className="text-[11px] text-[#71717A] dark:text-[#8E929B]">
                            {billingStatus?.cancelAtPeriodEnd
                              ? t('settings.endsOn', { date: periodEndText })
                              : t('settings.renewsOn', { date: periodEndText })}
                          </div>
                        </div>

                        {onCancelSubscription && !billingStatus?.cancelAtPeriodEnd && (
                          <button
                            type="button"
                            disabled={busyAction !== null}
                            onClick={async () => {
                              setBusyAction('cancel');
                              try {
                                await onCancelSubscription();
                              } finally {
                                setBusyAction(null);
                              }
                            }}
                            className="inline-flex items-center gap-1.5 px-3 py-1.5 text-[11px] font-medium rounded-lg border border-black/[0.09] dark:border-white/[0.09] text-[#52525B] dark:text-[#C4C7CE] hover:bg-black/[0.04] dark:hover:bg-white/[0.06] transition-colors disabled:opacity-50"
                          >
                            {busyAction === 'cancel'
                              ? t('settings.canceling')
                              : billingStatus?.provider === 'patreon'
                                ? t('settings.manageOnPatreon')
                                : t('settings.cancelAutoRenew')}
                          </button>
                        )}
                      </div>
                    )}
                  </div>
                </div>

                {/* Billing cycle toggle */}
                <div className="flex items-center justify-between gap-3">
                  <div className="inline-flex items-center rounded-xl bg-black/[0.05] dark:bg-white/[0.06] p-1 text-xs">
                    <button
                      type="button"
                      onClick={() => setBillingCycle('monthly')}
                      className={`px-3 py-1.5 rounded-lg font-medium transition-colors ${
                        billingCycle === 'monthly'
                          ? 'bg-white dark:bg-[#2A2C32] text-[#18181B] dark:text-white shadow-xs'
                          : 'text-[#71717A] dark:text-[#9AA0A6]'
                      }`}
                    >
                      {t('settings.billingCycleMonthly')}
                    </button>
                    <button
                      type="button"
                      onClick={() => setBillingCycle('yearly')}
                      className={`inline-flex items-center gap-1.5 px-3 py-1.5 rounded-lg font-medium transition-colors ${
                        billingCycle === 'yearly'
                          ? 'bg-white dark:bg-[#2A2C32] text-[#18181B] dark:text-white shadow-xs'
                          : 'text-[#71717A] dark:text-[#9AA0A6]'
                      }`}
                    >
                      <span>{t('settings.billingCycleYearly')}</span>
                      <span className="px-1.5 py-0.5 text-[10px] font-semibold rounded-md bg-emerald-500/15 text-emerald-600 dark:text-emerald-400">
                        {t('settings.save25')}
                      </span>
                    </button>
                  </div>

                  {(patreonAvailable || providers?.patreonConnected) && onSyncPatreon && (
                    <button
                      type="button"
                      disabled={busyAction !== null}
                      onClick={async () => {
                        setBusyAction('sync');
                        try {
                          await onSyncPatreon();
                        } finally {
                          setBusyAction(null);
                        }
                      }}
                      className="inline-flex items-center gap-1.5 px-3 py-1.5 text-xs font-medium rounded-xl border border-black/[0.08] dark:border-white/[0.08] text-[#3F3F46] dark:text-[#D4D7DD] hover:bg-black/[0.04] dark:hover:bg-white/[0.06] transition-colors disabled:opacity-50"
                    >
                      <RefreshCw
                        className={`w-3.5 h-3.5 ${busyAction === 'sync' ? 'animate-spin' : ''}`}
                        aria-hidden="true"
                      />
                      <span>
                        {busyAction === 'sync' ? t('settings.syncingPatreon') : t('settings.syncPatreon')}
                      </span>
                    </button>
                  )}
                </div>

                {/* Plans */}
                <div className="grid grid-cols-1 sm:grid-cols-2 gap-3.5">
                  <div
                    className={`p-4 rounded-xl border flex flex-col justify-between gap-4 ${
                      plan === 'free'
                        ? 'bg-white dark:bg-[#22242A] border-[#2563EB] dark:border-[#8AB4F8]'
                        : 'bg-white/60 dark:bg-[#1E1F23] border-black/[0.07] dark:border-white/[0.07]'
                    }`}
                  >
                    <div className="space-y-2.5">
                      <div className="flex items-baseline justify-between">
                        <span className="text-sm font-semibold text-[#18181B] dark:text-[#F1F3F4]">
                          Free
                        </span>
                        <span className="font-mono text-sm font-semibold text-[#18181B] dark:text-[#F1F3F4] tabular-nums">
                          $0 {t('settings.perMonth')}
                        </span>
                      </div>
                      <ul className="space-y-1.5 text-xs text-[#52525B] dark:text-[#A1A7B3]">
                        <li className="flex items-center gap-2">
                          <Check className="w-3.5 h-3.5 text-[#2563EB] dark:text-[#8AB4F8] shrink-0" aria-hidden="true" />
                          <span>{t('settings.free.feat1')}</span>
                        </li>
                        <li className="flex items-center gap-2">
                          <Check className="w-3.5 h-3.5 text-[#2563EB] dark:text-[#8AB4F8] shrink-0" aria-hidden="true" />
                          <span>{t('settings.free.feat2')}</span>
                        </li>
                        <li className="flex items-center gap-2">
                          <Check className="w-3.5 h-3.5 text-[#2563EB] dark:text-[#8AB4F8] shrink-0" aria-hidden="true" />
                          <span>{t('settings.free.feat3')}</span>
                        </li>
                      </ul>
                    </div>

                    {plan === 'free' ? (
                      <div className="w-full py-2 text-center text-xs font-medium rounded-xl border border-black/[0.08] dark:border-white/[0.08] text-[#71717A] dark:text-[#9AA0A6]">
                        {t('settings.currentPlan')}
                      </div>
                    ) : (
                      <p className="text-[11px] leading-relaxed text-[#71717A] dark:text-[#8E929B]">
                        {t('settings.freeAutoNote')}
                      </p>
                    )}
                  </div>

                  <div
                    className={`p-4 rounded-xl border flex flex-col justify-between gap-4 ${
                      plan === 'pro'
                        ? 'bg-white dark:bg-[#22242A] border-[#2563EB] dark:border-[#8AB4F8]'
                        : 'bg-white/60 dark:bg-[#1E1F23] border-black/[0.07] dark:border-white/[0.07]'
                    }`}
                  >
                    <div className="space-y-2.5">
                      <div className="flex items-baseline justify-between gap-2">
                        <span className="text-sm font-semibold text-[#18181B] dark:text-[#F1F3F4]">
                          Pro
                        </span>
                        <div className="text-right">
                          <span className="font-mono text-sm font-semibold text-[#18181B] dark:text-[#F1F3F4] tabular-nums">
                            {billingCycle === 'yearly'
                              ? `$${priceYearly.toFixed(2)} ${t('settings.perYear')}`
                              : `$${priceMonthly.toFixed(2)} ${t('settings.perMonth')}`}
                          </span>
                          {billingCycle === 'monthly' && (
                            <div className="text-[10.5px] font-mono text-[#71717A] dark:text-[#8E929B] tabular-nums">
                              {starsAmount} ⭐ {t('settings.per30Days')}
                            </div>
                          )}
                        </div>
                      </div>
                      <ul className="space-y-1.5 text-xs text-[#52525B] dark:text-[#A1A7B3]">
                        <li className="flex items-center gap-2">
                          <Check className="w-3.5 h-3.5 text-[#2563EB] dark:text-[#8AB4F8] shrink-0" aria-hidden="true" />
                          <span>{t('settings.pro.feat1')}</span>
                        </li>
                        <li className="flex items-center gap-2">
                          <Check className="w-3.5 h-3.5 text-[#2563EB] dark:text-[#8AB4F8] shrink-0" aria-hidden="true" />
                          <span>{t('settings.pro.feat2')}</span>
                        </li>
                        <li className="flex items-center gap-2">
                          <Check className="w-3.5 h-3.5 text-[#2563EB] dark:text-[#8AB4F8] shrink-0" aria-hidden="true" />
                          <span>{t('settings.pro.feat3')}</span>
                        </li>
                      </ul>
                    </div>

                    {plan === 'pro' ? (
                      <div className="w-full py-2 text-center text-xs font-semibold rounded-xl bg-[#2563EB]/10 dark:bg-[#8AB4F8]/15 text-[#2563EB] dark:text-[#8AB4F8]">
                        {t('settings.currentPlan')}
                      </div>
                    ) : (
                      <div className="space-y-2">
                        {(patreonConnected || !patreonAvailable) && patreonCampaignUrl ? (
                          <a
                            href={patreonCampaignUrl}
                            target="_blank"
                            rel="noopener noreferrer"
                            className="w-full py-2 px-3 inline-flex items-center justify-center gap-1.5 text-xs font-semibold rounded-xl text-white bg-[#18181B] dark:bg-[#E8EAED] dark:text-[#131314] hover:bg-[#2563EB] dark:hover:bg-white transition-colors"
                          >
                            <span>{t('settings.openPatreonCampaign')}</span>
                            <ExternalLink className="w-3.5 h-3.5 shrink-0" aria-hidden="true" />
                          </a>
                        ) : (
                          <button
                            type="button"
                            disabled={busyAction !== null || (!patreonAvailable && !patreonCampaignUrl)}
                            title={!patreonAvailable && !patreonCampaignUrl ? t('settings.providerNotConfigured') : undefined}
                            onClick={async () => {
                              if (!onCheckoutPatreon) return;
                              setBusyAction('patreon');
                              try {
                                await onCheckoutPatreon(billingCycle);
                              } finally {
                                setBusyAction(null);
                              }
                            }}
                            className="w-full py-2 px-3 inline-flex items-center justify-center gap-1.5 text-xs font-semibold rounded-xl text-white bg-[#18181B] dark:bg-[#E8EAED] dark:text-[#131314] hover:bg-[#2563EB] dark:hover:bg-white disabled:opacity-45 disabled:cursor-not-allowed transition-colors"
                          >
                            <span>{t('settings.payWithPatreon')}</span>
                            <ExternalLink className="w-3.5 h-3.5 shrink-0" aria-hidden="true" />
                          </button>
                        )}

                        {billingCycle === 'monthly' && (
                          <button
                            type="button"
                            disabled={busyAction !== null || !starsAvailable}
                            title={!starsAvailable ? t('settings.providerNotConfigured') : undefined}
                            onClick={async () => {
                              if (!onCheckoutTelegram) return;
                              setBusyAction('telegram');
                              try {
                                await onCheckoutTelegram();
                              } finally {
                                setBusyAction(null);
                              }
                            }}
                            className="w-full py-2 px-3 inline-flex items-center justify-center gap-1.5 text-xs font-semibold rounded-xl border border-black/[0.1] dark:border-white/[0.1] text-[#18181B] dark:text-[#F1F3F4] hover:bg-black/[0.04] dark:hover:bg-white/[0.06] disabled:opacity-45 disabled:cursor-not-allowed transition-colors"
                          >
                            <span>{t('settings.payWithStars', { stars: starsAmount })}</span>
                            <ExternalLink className="w-3.5 h-3.5 shrink-0" aria-hidden="true" />
                          </button>
                        )}
                      </div>
                    )}
                  </div>
                </div>

                {providers?.telegramBotUrl && (
                  <div className="p-4 rounded-xl bg-white dark:bg-[#202126] border border-black/[0.07] dark:border-white/[0.07] flex flex-wrap items-center justify-between gap-3">
                    <div className="flex items-start gap-3 min-w-0">
                      <div className="w-8 h-8 rounded-lg bg-[#2563EB]/10 dark:bg-[#8AB4F8]/10 text-[#2563EB] dark:text-[#8AB4F8] flex items-center justify-center shrink-0">
                        <MessageCircle className="w-4 h-4" aria-hidden="true" />
                      </div>
                      <div className="min-w-0">
                        <div className="flex flex-wrap items-center gap-2">
                          <span className="text-sm font-medium text-[#18181B] dark:text-[#F1F3F4]">
                            {t('settings.telegramBotTitle')}
                          </span>
                          {telegramConnected && (
                            <span className={connectedBadgeClass}>
                              <Check className="w-3 h-3 shrink-0" aria-hidden="true" />
                              <span>{t('settings.telegramConnectedBadge')}</span>
                            </span>
                          )}
                        </div>
                        <div className="text-xs text-[#71717A] dark:text-[#8E929B]">
                          {t('settings.telegramBotSubtitle')}
                        </div>
                      </div>
                    </div>

                    <a
                      href={providers.telegramBotUrl}
                      target="_blank"
                      rel="noopener noreferrer"
                      className="inline-flex items-center gap-1.5 px-3.5 py-2 text-xs font-medium rounded-xl border border-black/[0.09] dark:border-white/[0.09] text-[#18181B] dark:text-[#F1F3F4] hover:bg-black/[0.04] dark:hover:bg-white/[0.06] transition-colors whitespace-nowrap"
                    >
                      <span>{t('settings.openTelegramBot')}</span>
                      <ExternalLink className="w-3.5 h-3.5 shrink-0" aria-hidden="true" />
                    </a>
                  </div>
                )}
              </div>
            )}

            {tab === 'appearance' && (
              <div className="space-y-6">
                <div className="space-y-2.5">
                  <label className="text-xs font-medium text-[#52525B] dark:text-[#9AA0A6]">
                    {t('common.language')}
                  </label>
                  <LanguageSwitcher variant="cards" />
                </div>

                <div className="space-y-2.5 pt-4 border-t border-black/[0.07] dark:border-white/[0.07]">
                  <label className="text-xs font-medium text-[#52525B] dark:text-[#9AA0A6]">
                    {t('settings.themeLabel')}
                  </label>
                  <div className="grid grid-cols-2 gap-3">
                    <button
                      type="button"
                      onClick={() => onSetTheme(true)}
                      className={`p-3.5 rounded-xl border flex items-center gap-3 transition-colors ${
                        isDark
                          ? 'bg-white dark:bg-[#23252A] border-[#2563EB] dark:border-[#8AB4F8] text-[#18181B] dark:text-white'
                          : 'bg-white/60 dark:bg-[#1E1F23] border-black/[0.08] dark:border-white/[0.08] text-[#52525B] dark:text-[#9AA0A6]'
                      }`}
                    >
                      <Moon className="w-4 h-4 shrink-0" aria-hidden="true" />
                      <div className="text-left">
                        <div className="text-xs font-semibold">{t('settings.themeDark')}</div>
                        <div className="text-[11px] opacity-70">{t('settings.themeDarkSub')}</div>
                      </div>
                    </button>

                    <button
                      type="button"
                      onClick={() => onSetTheme(false)}
                      className={`p-3.5 rounded-xl border flex items-center gap-3 transition-colors ${
                        !isDark
                          ? 'bg-white dark:bg-[#23252A] border-[#2563EB] dark:border-[#8AB4F8] text-[#18181B] dark:text-white'
                          : 'bg-white/60 dark:bg-[#1E1F23] border-black/[0.08] dark:border-white/[0.08] text-[#52525B] dark:text-[#9AA0A6]'
                      }`}
                    >
                      <Sun className="w-4 h-4 shrink-0" aria-hidden="true" />
                      <div className="text-left">
                        <div className="text-xs font-semibold">{t('settings.themeLight')}</div>
                        <div className="text-[11px] opacity-70">{t('settings.themeLightSub')}</div>
                      </div>
                    </button>
                  </div>
                </div>

                <div className="space-y-2 pt-4 border-t border-black/[0.07] dark:border-white/[0.07]">
                  <label
                    htmlFor="default-style-select"
                    className="text-xs font-medium text-[#52525B] dark:text-[#9AA0A6]"
                  >
                    {t('settings.defaultStyleLabel')}
                  </label>
                  <select
                    id="default-style-select"
                    value={selectedStyleId}
                    onChange={(e) => onSelectStyle(e.target.value)}
                    className="w-full px-3 py-2 text-sm bg-white dark:bg-[#202126] border border-black/[0.08] dark:border-white/[0.08] rounded-xl text-[#18181B] dark:text-[#F1F3F4] focus:outline-none focus:border-[#2563EB]"
                  >
                    {styles.map((s) => (
                      <option key={s.id} value={s.id}>
                        {s.name}
                      </option>
                    ))}
                  </select>
                </div>
              </div>
            )}

            {tab === 'data' && (
              <div className="space-y-5">
                <div className="p-4 rounded-xl bg-white dark:bg-[#202126] border border-black/[0.07] dark:border-white/[0.07] flex items-center justify-between gap-4">
                  <div>
                    <div className="text-sm font-medium text-[#18181B] dark:text-[#F1F3F4]">
                      {t('settings.backupTitle')}
                    </div>
                    <div className="text-xs text-[#71717A] dark:text-[#8E929B] tabular-nums">
                      {t('settings.backupSub', {
                        decks: fc(totalDecks, 'decks'),
                        cards: fc(totalCards, 'cards'),
                      })}
                    </div>
                  </div>
                  <button
                    type="button"
                    onClick={() => {
                      if (onExportBackup) {
                        onExportBackup();
                      } else {
                        onNotify(t('settings.backupDone'));
                      }
                    }}
                    className="inline-flex items-center gap-1.5 px-3.5 py-2 text-xs font-medium text-[#18181B] dark:text-[#E8EAED] bg-black/[0.05] dark:bg-white/[0.08] hover:bg-black/[0.09] dark:hover:bg-white/[0.12] rounded-xl transition-colors whitespace-nowrap"
                  >
                    <Download className="w-3.5 h-3.5" aria-hidden="true" />
                    <span>{t('settings.export')}</span>
                  </button>
                </div>

                <div className="p-4 rounded-xl bg-white dark:bg-[#202126] border border-black/[0.07] dark:border-white/[0.07] flex items-center justify-between gap-4">
                  <div>
                    <div className="text-sm font-medium text-[#18181B] dark:text-[#F1F3F4]">
                      {t('settings.clearCacheTitle')}
                    </div>
                    <div className="text-xs text-[#71717A] dark:text-[#8E929B]">
                      {t('settings.clearCacheSub')}
                    </div>
                  </div>
                  <button
                    type="button"
                    onClick={() => {
                      if (onClearCache) {
                        onClearCache();
                      } else {
                        onNotify(t('settings.clearCacheDone'));
                      }
                    }}
                    className="px-3.5 py-2 text-xs font-medium text-[#52525B] dark:text-[#B0B5BE] border border-black/[0.08] dark:border-white/[0.08] hover:bg-black/[0.04] dark:hover:bg-white/[0.06] rounded-xl transition-colors whitespace-nowrap"
                  >
                    {t('settings.clear')}
                  </button>
                </div>

                <div className="pt-4 border-t border-black/[0.07] dark:border-white/[0.07] space-y-2.5">
                  <div className="text-xs font-medium text-[#52525B] dark:text-[#9AA0A6]">
                    {t('settings.legalSection')}
                  </div>
                  <div className="flex flex-wrap gap-2">
                    <a
                      href="/privacy"
                      onClick={(e) => {
                        if (onOpenLegal) {
                          e.preventDefault();
                          onOpenLegal('privacy');
                        }
                      }}
                      className="inline-flex items-center gap-1.5 px-3 py-2 text-xs font-medium rounded-xl bg-white dark:bg-[#202126] border border-black/[0.08] dark:border-white/[0.08] text-[#18181B] dark:text-[#E8EAED] hover:bg-black/[0.03] dark:hover:bg-white/[0.06] transition-colors"
                    >
                      <ShieldCheck className="w-3.5 h-3.5 text-[#2563EB] dark:text-[#8AB4F8]" aria-hidden="true" />
                      <span>{t('legal.privacyPolicy')}</span>
                    </a>
                    <a
                      href="/terms"
                      onClick={(e) => {
                        if (onOpenLegal) {
                          e.preventDefault();
                          onOpenLegal('terms');
                        }
                      }}
                      className="inline-flex items-center gap-1.5 px-3 py-2 text-xs font-medium rounded-xl bg-white dark:bg-[#202126] border border-black/[0.08] dark:border-white/[0.08] text-[#18181B] dark:text-[#E8EAED] hover:bg-black/[0.03] dark:hover:bg-white/[0.06] transition-colors"
                    >
                      <FileText className="w-3.5 h-3.5 text-[#2563EB] dark:text-[#8AB4F8]" aria-hidden="true" />
                      <span>{t('legal.termsOfService')}</span>
                    </a>
                  </div>
                </div>
              </div>
            )}
          </div>
        </div>
      </div>
    </div>
  );
}
