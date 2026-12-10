import { useEffect, useState } from 'react';
import { ArrowLeft, ArrowRight, CheckCircle2, Eye, EyeOff, MailCheck, Moon, RefreshCw, Sun } from 'lucide-react';
import { isEmailNotConfirmedError } from '../lib/api';
import { useI18n } from '../lib/i18n';
import { LanguageSwitcher } from './LanguageSwitcher';
import type { LegalDocType } from './LegalModal';

export type AuthScreenMode = 'login' | 'signup' | 'forgot' | 'reset_password';

export interface AuthSubmitResult {
  needsConfirmation?: boolean;
  alreadyRegistered?: boolean;
}

interface LoginScreenProps {
  onLogin: (
    email: string,
    password: string,
    mode: 'login' | 'signup',
    displayName?: string
  ) => Promise<AuthSubmitResult | void> | void;
  onResendConfirmation?: (email: string) => Promise<void>;
  onRequestPasswordReset?: (email: string) => Promise<void>;
  onCompletePasswordReset?: (newPassword: string) => Promise<void>;
  isDark: boolean;
  onToggleTheme: () => void;
  isPhoneFrame?: boolean;
  initialError?: string | null;
  initialMode?: AuthScreenMode;
  onOpenLegal?: (doc: LegalDocType) => void;
}

export function LoginScreen({
  onLogin,
  onResendConfirmation,
  onRequestPasswordReset,
  onCompletePasswordReset,
  isDark,
  onToggleTheme,
  isPhoneFrame = false,
  initialError = null,
  initialMode = 'login',
  onOpenLegal,
}: LoginScreenProps) {
  const { t } = useI18n();
  const [mode, setMode] = useState<AuthScreenMode>(initialMode);
  const [email, setEmail] = useState('');
  const [displayName, setDisplayName] = useState('');
  const [password, setPassword] = useState('');
  const [confirmPassword, setConfirmPassword] = useState('');
  const [showPassword, setShowPassword] = useState(false);
  const [error, setError] = useState<string | null>(initialError);
  const [submitting, setSubmitting] = useState(false);

  const [pendingConfirmEmail, setPendingConfirmEmail] = useState<string | null>(null);
  const [alreadyRegisteredError, setAlreadyRegisteredError] = useState(false);
  const [needsResendFromLogin, setNeedsResendFromLogin] = useState(false);
  const [forgotSentEmail, setForgotSentEmail] = useState<string | null>(null);

  const [resendCooldown, setResendCooldown] = useState(0);
  const [resending, setResending] = useState(false);
  const [resendStatus, setResendStatus] = useState<string | null>(null);

  useEffect(() => {
    setError(initialError);
  }, [initialError]);

  useEffect(() => {
    setMode(initialMode);
  }, [initialMode]);

  useEffect(() => {
    if (resendCooldown <= 0) return;
    const timer = window.setInterval(() => {
      setResendCooldown((prev) => (prev <= 1 ? 0 : prev - 1));
    }, 1000);
    return () => window.clearInterval(timer);
  }, [resendCooldown]);

  const switchMode = (nextMode: AuthScreenMode) => {
    setMode(nextMode);
    setError(null);
    setPendingConfirmEmail(null);
    setAlreadyRegisteredError(false);
    setNeedsResendFromLogin(false);
    setForgotSentEmail(null);
    setResendStatus(null);
    setConfirmPassword('');
    if (nextMode === 'forgot' || nextMode === 'reset_password') {
      setPassword('');
    }
  };

  const handleResend = async (targetEmail: string) => {
    if (!onResendConfirmation || resendCooldown > 0 || resending) return;
    setError(null);
    setResendStatus(null);
    setResending(true);
    try {
      await onResendConfirmation(targetEmail.trim());
      setResendCooldown(60);
      setResendStatus(t('auth.resendSuccess'));
    } catch (err) {
      setError(err instanceof Error ? err.message : t('auth.resendFailed'));
    } finally {
      setResending(false);
    }
  };

  const handleSubmit = async (e: React.FormEvent) => {
    e.preventDefault();
    setError(null);
    setAlreadyRegisteredError(false);
    setNeedsResendFromLogin(false);
    setResendStatus(null);

    if (mode === 'forgot') {
      const trimmedEmail = email.trim();
      if (!trimmedEmail || !trimmedEmail.includes('@')) {
        setError(t('auth.err.invalidEmail'));
        return;
      }
      if (!onRequestPasswordReset) {
        setError(t('auth.err.resetUnavailable'));
        return;
      }
      setSubmitting(true);
      try {
        await onRequestPasswordReset(trimmedEmail);
        setForgotSentEmail(trimmedEmail);
      } catch (err) {
        setError(err instanceof Error ? err.message : t('auth.err.resetSendFailed'));
      } finally {
        setSubmitting(false);
      }
      return;
    }

    if (mode === 'reset_password') {
      if (password.trim().length < 6) {
        setError(t('auth.err.newPasswordShort'));
        return;
      }
      if (password !== confirmPassword) {
        setError(t('auth.err.passwordsMismatch'));
        return;
      }
      if (!onCompletePasswordReset) {
        setError(t('auth.err.updateUnavailable'));
        return;
      }
      setSubmitting(true);
      try {
        await onCompletePasswordReset(password);
      } catch (err) {
        setError(err instanceof Error ? err.message : t('auth.err.updateFailed'));
      } finally {
        setSubmitting(false);
      }
      return;
    }

    const trimmedEmail = email.trim();
    if (!trimmedEmail || !trimmedEmail.includes('@')) {
      setError(t('auth.err.invalidEmail'));
      return;
    }
    if (password.trim().length < 6) {
      setError(t('auth.err.passwordShort'));
      return;
    }
    if (mode === 'signup' && password !== confirmPassword) {
      setError(t('auth.err.passwordsMismatch'));
      return;
    }

    setSubmitting(true);
    try {
      const result = await onLogin(
        trimmedEmail,
        password,
        mode,
        mode === 'signup' ? displayName.trim() || undefined : undefined
      );
      if (mode === 'signup' && result?.alreadyRegistered) {
        setAlreadyRegisteredError(true);
        setError(t('auth.err.alreadyRegistered'));
        return;
      }
      if (mode === 'signup' && result?.needsConfirmation) {
        setPendingConfirmEmail(trimmedEmail);
        return;
      }
    } catch (err) {
      setError(err instanceof Error ? err.message : t('auth.err.loginFailed'));
      if (mode === 'login' && isEmailNotConfirmedError(err)) {
        setNeedsResendFromLogin(true);
      }
    } finally {
      setSubmitting(false);
    }
  };

  const heading =
    mode === 'login'
      ? t('auth.heading.login')
      : mode === 'signup'
        ? t('auth.heading.signup')
        : mode === 'forgot'
          ? t('auth.heading.forgot')
          : t('auth.heading.reset');

  const subtitle =
    mode === 'login'
      ? t('auth.subtitle.login')
      : mode === 'signup'
        ? t('auth.subtitle.signup')
        : mode === 'forgot'
          ? t('auth.subtitle.forgot')
          : t('auth.subtitle.reset');

  return (
    <div
      className={`relative w-full flex flex-col justify-between bg-[#F9F9F7] dark:bg-[#131314] text-[#18181B] dark:text-[#E8EAED] ${
        isPhoneFrame
          ? 'h-full overflow-y-auto px-5 py-5'
          : 'h-full flex-1 overflow-y-auto overscroll-contain px-5 py-5 sm:px-6 sm:py-6'
      }`}
    >
      {/* Top minimal bar */}
      <div className="w-full max-w-5xl mx-auto flex items-center justify-between gap-4">
        <span className="text-[15px] font-semibold tracking-tight text-[#18181B] dark:text-[#F1F3F4]">
          Anki AI Workspace
        </span>

        <div className="flex items-center gap-2">
          <LanguageSwitcher variant="compact" />
          <button
            type="button"
            onClick={onToggleTheme}
            aria-label={isDark ? t('auth.lightTheme') : t('auth.darkTheme')}
            className="p-2 text-[#71717A] dark:text-[#9AA0A6] hover:text-[#18181B] dark:hover:text-white hover:bg-black/[0.05] dark:hover:bg-white/[0.06] rounded-lg transition-colors"
          >
            {isDark ? (
              <Sun className="w-4 h-4" aria-hidden="true" />
            ) : (
              <Moon className="w-4 h-4" aria-hidden="true" />
            )}
          </button>
        </div>
      </div>

      {/* Centered editorial auth card */}
      <div className="w-full max-w-[380px] mx-auto my-auto py-8 space-y-7">
        <div className="space-y-2 text-center">
          <h1
            className={`font-serif font-medium tracking-tight text-[#18181B] dark:text-[#F1F3F4] ${
              isPhoneFrame ? 'text-2xl' : 'text-3xl'
            }`}
          >
            {pendingConfirmEmail ? t('auth.heading.confirmEmail') : heading}
          </h1>
          <p className="text-sm text-[#71717A] dark:text-[#9AA0A6] leading-relaxed">
            {pendingConfirmEmail ? t('auth.subtitle.confirmEmail') : subtitle}
          </p>
        </div>

        {/* Clean mode switcher for login/signup */}
        {(mode === 'login' || mode === 'signup') && !pendingConfirmEmail && (
          <div className="grid grid-cols-2 gap-1 p-1 rounded-xl bg-black/[0.05] dark:bg-white/[0.05]">
            <button
              type="button"
              onClick={() => switchMode('login')}
              className={`py-2 text-xs font-medium rounded-lg transition-colors ${
                mode === 'login'
                  ? 'bg-white dark:bg-[#24262B] text-[#18181B] dark:text-white shadow-xs'
                  : 'text-[#52525B] dark:text-[#9AA0A6] hover:text-[#18181B] dark:hover:text-white'
              }`}
            >
              {t('auth.tab.login')}
            </button>
            <button
              type="button"
              onClick={() => switchMode('signup')}
              className={`py-2 text-xs font-medium rounded-lg transition-colors ${
                mode === 'signup'
                  ? 'bg-white dark:bg-[#24262B] text-[#18181B] dark:text-white shadow-xs'
                  : 'text-[#52525B] dark:text-[#9AA0A6] hover:text-[#18181B] dark:hover:text-white'
              }`}
            >
              {t('auth.tab.signup')}
            </button>
          </div>
        )}

        {pendingConfirmEmail ? (
          <div className="space-y-4">
            <div className="p-4 rounded-2xl bg-[#2563EB]/[0.07] dark:bg-[#8AB4F8]/[0.09] border border-[#2563EB]/20 dark:border-[#8AB4F8]/20 space-y-2.5">
              <div className="flex items-center gap-2 text-sm font-semibold text-[#1D4ED8] dark:text-[#8AB4F8]">
                <MailCheck className="w-4 h-4 shrink-0" aria-hidden="true" />
                <span>{t('auth.confirmSentTitle')}</span>
              </div>
              <p className="text-xs text-[#3F3F46] dark:text-[#C4C7C5] leading-relaxed">
                {t('auth.confirmSentBodyBefore')}{' '}
                <span className="font-semibold text-[#18181B] dark:text-white">
                  {pendingConfirmEmail}
                </span>
                {t('auth.confirmSentBodyAfter')}
              </p>
            </div>

            {resendStatus && (
              <div
                role="status"
                className="px-3.5 py-2.5 rounded-xl bg-emerald-500/10 border border-emerald-500/20 text-xs text-emerald-700 dark:text-emerald-300"
              >
                {resendStatus}
              </div>
            )}

            {error && (
              <div
                role="alert"
                className="px-3.5 py-2.5 rounded-xl bg-red-500/10 border border-red-500/20 text-xs text-red-600 dark:text-red-400"
              >
                {error}
              </div>
            )}

            <div className="space-y-2.5">
              {onResendConfirmation && (
                <button
                  type="button"
                  disabled={resendCooldown > 0 || resending}
                  onClick={() => void handleResend(pendingConfirmEmail)}
                  className="w-full py-2.5 px-4 inline-flex items-center justify-center gap-2 text-xs font-semibold text-[#18181B] dark:text-[#E8EAED] bg-white dark:bg-[#1E1F23] border border-black/[0.1] dark:border-white/[0.1] hover:border-black/[0.2] dark:hover:border-white/[0.2] rounded-xl transition-colors disabled:opacity-60"
                >
                  <RefreshCw className={`w-3.5 h-3.5 ${resending ? 'animate-spin' : ''}`} aria-hidden="true" />
                  <span>
                    {resending
                      ? t('auth.resending')
                      : resendCooldown > 0
                        ? t('auth.resendCooldown', { sec: resendCooldown })
                        : t('auth.resendButton')}
                  </span>
                </button>
              )}

              <button
                type="button"
                onClick={() => switchMode('login')}
                className="w-full py-2.5 px-4 inline-flex items-center justify-center gap-2 text-sm font-semibold text-white bg-[#18181B] dark:bg-[#E8EAED] dark:text-[#131314] hover:bg-[#2563EB] dark:hover:bg-white rounded-xl transition-colors"
              >
                <span>{t('auth.goToLogin')}</span>
                <ArrowRight className="w-4 h-4 shrink-0" aria-hidden="true" />
              </button>
            </div>
          </div>
        ) : mode === 'forgot' && forgotSentEmail ? (
          <div className="space-y-4">
            <div className="p-4 rounded-2xl bg-emerald-500/10 border border-emerald-500/20 space-y-2">
              <div className="flex items-center gap-2 text-sm font-semibold text-emerald-700 dark:text-emerald-300">
                <CheckCircle2 className="w-4 h-4 shrink-0" aria-hidden="true" />
                <span>{t('auth.forgotSentTitle')}</span>
              </div>
              <p className="text-xs text-[#3F3F46] dark:text-[#C4C7C5] leading-relaxed">
                {t('auth.forgotSentBodyBefore')}{' '}
                <span className="font-semibold text-[#18181B] dark:text-white">{forgotSentEmail}</span>{' '}
                {t('auth.forgotSentBodyAfter')}
              </p>
            </div>

            <button
              type="button"
              onClick={() => switchMode('login')}
              className="w-full py-2.5 px-4 inline-flex items-center justify-center gap-2 text-sm font-semibold text-white bg-[#18181B] dark:bg-[#E8EAED] dark:text-[#131314] hover:bg-[#2563EB] dark:hover:bg-white rounded-xl transition-colors"
            >
              <ArrowLeft className="w-4 h-4 shrink-0" aria-hidden="true" />
              <span>{t('auth.backToLogin')}</span>
            </button>
          </div>
        ) : (
          <form onSubmit={handleSubmit} className="space-y-4">
            {mode === 'signup' && (
              <div className="space-y-1.5">
                <label
                  htmlFor="demo-signup-name"
                  className="text-xs font-medium text-[#52525B] dark:text-[#A1A7B3]"
                >
                  {t('auth.nameLabel')}
                </label>
                <input
                  id="demo-signup-name"
                  type="text"
                  autoComplete="name"
                  value={displayName}
                  onChange={(e) => setDisplayName(e.target.value)}
                  placeholder={t('auth.namePlaceholder')}
                  className="w-full px-3.5 py-2.5 text-[16px] sm:text-sm bg-white dark:bg-[#1E1F23] border border-black/[0.1] dark:border-white/[0.09] rounded-xl text-[#18181B] dark:text-[#F1F3F4] placeholder:text-[#8A8F98] focus:outline-none focus:border-[#2563EB] dark:focus:border-[#8AB4F8] transition-colors"
                />
              </div>
            )}

            {(mode === 'login' || mode === 'signup' || mode === 'forgot') && (
              <div className="space-y-1.5">
                <label
                  htmlFor="demo-login-email"
                  className="text-xs font-medium text-[#52525B] dark:text-[#A1A7B3]"
                >
                  {t('auth.emailLabel')}
                </label>
                <input
                  id="demo-login-email"
                  type="email"
                  autoComplete="email"
                  value={email}
                  onChange={(e) => setEmail(e.target.value)}
                  placeholder="name@example.com"
                  className="w-full px-3.5 py-2.5 text-[16px] sm:text-sm bg-white dark:bg-[#1E1F23] border border-black/[0.1] dark:border-white/[0.09] rounded-xl text-[#18181B] dark:text-[#F1F3F4] placeholder:text-[#8A8F98] focus:outline-none focus:border-[#2563EB] dark:focus:border-[#8AB4F8] transition-colors"
                />
              </div>
            )}

            {(mode === 'login' || mode === 'signup' || mode === 'reset_password') && (
              <div className="space-y-1.5">
                <div className="flex items-center justify-between gap-2">
                  <label
                    htmlFor="demo-login-password"
                    className="text-xs font-medium text-[#52525B] dark:text-[#A1A7B3]"
                  >
                    {mode === 'reset_password' ? t('auth.newPasswordLabel') : t('auth.passwordLabel')}
                  </label>
                  {mode === 'login' && (
                    <button
                      type="button"
                      onClick={() => switchMode('forgot')}
                      className="text-[11px] text-[#71717A] dark:text-[#8E929B] hover:text-[#18181B] dark:hover:text-white transition-colors"
                    >
                      {t('auth.forgotPassword')}
                    </button>
                  )}
                </div>

                <div className="relative">
                  <input
                    id="demo-login-password"
                    type={showPassword ? 'text' : 'password'}
                    autoComplete={mode === 'login' ? 'current-password' : 'new-password'}
                    value={password}
                    onChange={(e) => setPassword(e.target.value)}
                    placeholder={t('auth.passwordPlaceholder')}
                    className="w-full pl-3.5 pr-10 py-2.5 text-[16px] sm:text-sm bg-white dark:bg-[#1E1F23] border border-black/[0.1] dark:border-white/[0.09] rounded-xl text-[#18181B] dark:text-[#F1F3F4] placeholder:text-[#8A8F98] focus:outline-none focus:border-[#2563EB] dark:focus:border-[#8AB4F8] transition-colors"
                  />
                  <button
                    type="button"
                    onClick={() => setShowPassword((v) => !v)}
                    aria-label={showPassword ? t('auth.hidePassword') : t('auth.showPassword')}
                    className="absolute right-2.5 top-1/2 -translate-y-1/2 p-1.5 text-[#71717A] hover:text-[#18181B] dark:hover:text-white rounded-md"
                  >
                    {showPassword ? (
                      <EyeOff className="w-4 h-4" aria-hidden="true" />
                    ) : (
                      <Eye className="w-4 h-4" aria-hidden="true" />
                    )}
                  </button>
                </div>
              </div>
            )}

            {(mode === 'signup' || mode === 'reset_password') && (
              <div className="space-y-1.5">
                <label
                  htmlFor="demo-login-confirm-password"
                  className="text-xs font-medium text-[#52525B] dark:text-[#A1A7B3]"
                >
                  {t('auth.confirmPasswordLabel')}
                </label>
                <input
                  id="demo-login-confirm-password"
                  type={showPassword ? 'text' : 'password'}
                  autoComplete="new-password"
                  value={confirmPassword}
                  onChange={(e) => setConfirmPassword(e.target.value)}
                  placeholder={t('auth.confirmPasswordPlaceholder')}
                  className="w-full px-3.5 py-2.5 text-[16px] sm:text-sm bg-white dark:bg-[#1E1F23] border border-black/[0.1] dark:border-white/[0.09] rounded-xl text-[#18181B] dark:text-[#F1F3F4] placeholder:text-[#8A8F98] focus:outline-none focus:border-[#2563EB] dark:focus:border-[#8AB4F8] transition-colors"
                />
              </div>
            )}

            {resendStatus && (
              <div
                role="status"
                className="px-3.5 py-2.5 rounded-xl bg-emerald-500/10 border border-emerald-500/20 text-xs text-emerald-700 dark:text-emerald-300"
              >
                {resendStatus}
              </div>
            )}

            {error && (
              <div
                role="alert"
                className="px-3.5 py-2.5 rounded-xl bg-red-500/10 border border-red-500/20 text-xs text-red-600 dark:text-red-400 space-y-2"
              >
                <div>{error}</div>
                {alreadyRegisteredError && (
                  <button
                    type="button"
                    onClick={() => switchMode('login')}
                    className="font-semibold underline underline-offset-2 hover:opacity-80"
                  >
                    {t('auth.goToLogin')}
                  </button>
                )}
                {needsResendFromLogin && onResendConfirmation && email.trim() && (
                  <button
                    type="button"
                    disabled={resendCooldown > 0 || resending}
                    onClick={() => void handleResend(email)}
                    className="inline-flex items-center gap-1.5 font-semibold underline underline-offset-2 hover:opacity-80 disabled:opacity-60"
                  >
                    <RefreshCw className={`w-3 h-3 ${resending ? 'animate-spin' : ''}`} aria-hidden="true" />
                    <span>
                      {resending
                        ? t('auth.resending')
                        : resendCooldown > 0
                          ? t('auth.resendCooldown', { sec: resendCooldown })
                          : t('auth.resendConfirmButton')}
                    </span>
                  </button>
                )}
              </div>
            )}

            <button
              type="submit"
              disabled={submitting}
              className="w-full py-2.5 px-4 inline-flex items-center justify-center gap-2 text-sm font-semibold text-white bg-[#18181B] dark:bg-[#E8EAED] dark:text-[#131314] hover:bg-[#2563EB] dark:hover:bg-white rounded-xl transition-colors disabled:opacity-60"
            >
              <span>
                {submitting
                  ? t('auth.wait')
                  : mode === 'login'
                    ? t('auth.submit.login')
                    : mode === 'signup'
                      ? t('auth.submit.signup')
                      : mode === 'forgot'
                        ? t('auth.submit.forgot')
                        : t('auth.submit.reset')}
              </span>
              <ArrowRight className="w-4 h-4 shrink-0" aria-hidden="true" />
            </button>

            {(mode === 'forgot' || mode === 'reset_password') && (
              <button
                type="button"
                onClick={() => switchMode('login')}
                className="w-full py-2 text-xs font-medium text-[#71717A] dark:text-[#9AA0A6] hover:text-[#18181B] dark:hover:text-white transition-colors"
              >
                {t('auth.backToLogin')}
              </button>
            )}
          </form>
        )}
      </div>

      {/* Quiet bottom caption & legal links */}
      <div className="w-full max-w-5xl mx-auto text-center text-[11px] text-[#8A8F98] dark:text-[#6E737D] space-y-1.5">
        <div>
          {t('auth.legalNoticeBefore')}{' '}
          <a
            href="/terms"
            onClick={(e) => {
              if (onOpenLegal) {
                e.preventDefault();
                onOpenLegal('terms');
              }
            }}
            className="underline underline-offset-2 hover:text-[#18181B] dark:hover:text-[#E8EAED] transition-colors"
          >
            {t('legal.termsOfService')}
          </a>{' '}
          {t('auth.legalNoticeAnd')}{' '}
          <a
            href="/privacy"
            onClick={(e) => {
              if (onOpenLegal) {
                e.preventDefault();
                onOpenLegal('privacy');
              }
            }}
            className="underline underline-offset-2 hover:text-[#18181B] dark:hover:text-[#E8EAED] transition-colors"
          >
            {t('legal.privacyPolicy')}
          </a>
        </div>
        <div>{t('auth.footerCaption')}</div>
      </div>
    </div>
  );
}
