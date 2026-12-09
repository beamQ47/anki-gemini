import { Globe } from 'lucide-react';
import { useI18n, type Language } from '../lib/i18n';

interface LanguageSwitcherProps {
  variant?: 'compact' | 'cards';
  className?: string;
}

const LANGUAGES: Array<{ code: Language; short: string }> = [
  { code: 'uk', short: 'UA' },
  { code: 'en', short: 'EN' },
];

export function LanguageSwitcher({
  variant = 'compact',
  className = '',
}: LanguageSwitcherProps) {
  const { lang, setLang, t } = useI18n();

  if (variant === 'cards') {
    return (
      <div className={`grid grid-cols-2 gap-3 ${className}`} role="radiogroup" aria-label={t('common.language')}>
        <button
          type="button"
          role="radio"
          aria-checked={lang === 'uk'}
          onClick={() => setLang('uk')}
          className={`p-3.5 rounded-xl border flex items-center gap-3 transition-colors ${
            lang === 'uk'
              ? 'bg-white dark:bg-[#23252A] border-[#2563EB] dark:border-[#8AB4F8] text-[#18181B] dark:text-white'
              : 'bg-white/60 dark:bg-[#1E1F23] border-black/[0.08] dark:border-white/[0.08] text-[#52525B] dark:text-[#9AA0A6] hover:border-black/[0.15] dark:hover:border-white/[0.15]'
          }`}
        >
          <span className="w-7 h-7 rounded-lg bg-black/[0.05] dark:bg-white/[0.07] text-[11px] font-semibold flex items-center justify-center shrink-0">
            UA
          </span>
          <div className="text-left min-w-0">
            <div className="text-xs font-semibold truncate">{t('common.langUk')}</div>
            <div className="text-[11px] opacity-70 truncate">{t('common.langUkSub')}</div>
          </div>
        </button>

        <button
          type="button"
          role="radio"
          aria-checked={lang === 'en'}
          onClick={() => setLang('en')}
          className={`p-3.5 rounded-xl border flex items-center gap-3 transition-colors ${
            lang === 'en'
              ? 'bg-white dark:bg-[#23252A] border-[#2563EB] dark:border-[#8AB4F8] text-[#18181B] dark:text-white'
              : 'bg-white/60 dark:bg-[#1E1F23] border-black/[0.08] dark:border-white/[0.08] text-[#52525B] dark:text-[#9AA0A6] hover:border-black/[0.15] dark:hover:border-white/[0.15]'
          }`}
        >
          <span className="w-7 h-7 rounded-lg bg-black/[0.05] dark:bg-white/[0.07] text-[11px] font-semibold flex items-center justify-center shrink-0">
            EN
          </span>
          <div className="text-left min-w-0">
            <div className="text-xs font-semibold truncate">{t('common.langEn')}</div>
            <div className="text-[11px] opacity-70 truncate">{t('common.langEnSub')}</div>
          </div>
        </button>
      </div>
    );
  }

  return (
    <div
      role="group"
      aria-label={t('common.switchLanguage')}
      className={`inline-flex items-center gap-0.5 p-0.5 rounded-lg bg-black/[0.05] dark:bg-white/[0.06] text-[11px] ${className}`}
    >
      <Globe
        className="w-3.5 h-3.5 ml-1.5 mr-0.5 text-[#71717A] dark:text-[#9AA0A6] shrink-0"
        aria-hidden="true"
      />
      {LANGUAGES.map((item) => {
        const active = lang === item.code;
        return (
          <button
            key={item.code}
            type="button"
            onClick={() => setLang(item.code)}
            aria-pressed={active}
            className={`px-2 py-1 rounded-md font-medium transition-colors ${
              active
                ? 'bg-white dark:bg-[#2A2C32] text-[#18181B] dark:text-white shadow-xs'
                : 'text-[#71717A] dark:text-[#9AA0A6] hover:text-[#18181B] dark:hover:text-white'
            }`}
          >
            {item.short}
          </button>
        );
      })}
    </div>
  );
}
