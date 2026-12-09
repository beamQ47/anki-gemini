import { createContext, useCallback, useContext, useEffect, useMemo, useState, type ReactNode } from 'react';
import { uk, type TranslationKey } from './translations/uk';
import { en } from './translations/en';

export type Language = 'uk' | 'en';
export type { TranslationKey };

export const LANG_STORAGE_KEY = 'anki-ai-workspace-lang-v1';

const DICTIONARIES: Record<Language, Record<TranslationKey, string>> = { uk, en };

function readInitialLanguage(): Language {
  try {
    if (typeof localStorage !== 'undefined') {
      const saved = localStorage.getItem(LANG_STORAGE_KEY);
      if (saved === 'uk' || saved === 'en') return saved;
    }
  } catch {
    // ignore storage errors
  }
  return 'uk';
}

let currentLanguage: Language = readInitialLanguage();

export function getCurrentLang(): Language {
  return currentLanguage;
}

export function setCurrentLang(lang: Language): void {
  currentLanguage = lang;
  try {
    if (typeof localStorage !== 'undefined') {
      localStorage.setItem(LANG_STORAGE_KEY, lang);
    }
  } catch {
    // ignore storage errors
  }
  if (typeof document !== 'undefined') {
    document.documentElement.lang = lang;
    document.title = DICTIONARIES[lang]['app.title'];
  }
}

export function translate(
  key: TranslationKey,
  params?: Record<string, string | number>,
  lang: Language = currentLanguage
): string {
  const dict = DICTIONARIES[lang] ?? uk;
  let template: string = dict[key] ?? uk[key] ?? key;
  if (params) {
    for (const [k, v] of Object.entries(params)) {
      template = template.replaceAll(`{${k}}`, String(v));
    }
  }
  return template;
}

export type CountNoun = 'cards' | 'decks' | 'fields' | 'changes' | 'rules';

function pluralUk(n: number, one: string, few: string, many: string): string {
  const abs = Math.abs(n) % 100;
  const mod10 = abs % 10;
  if (abs >= 11 && abs <= 19) return many;
  if (mod10 === 1) return one;
  if (mod10 >= 2 && mod10 <= 4) return few;
  return many;
}

const UK_NOUNS: Record<CountNoun, [string, string, string]> = {
  cards: ['картка', 'картки', 'карток'],
  decks: ['колода', 'колоди', 'колод'],
  fields: ['поле', 'поля', 'полів'],
  changes: ['зміна', 'зміни', 'змін'],
  rules: ['CSS-правило', 'CSS-правила', 'CSS-правил'],
};

const EN_NOUNS: Record<CountNoun, [string, string]> = {
  cards: ['card', 'cards'],
  decks: ['deck', 'decks'],
  fields: ['field', 'fields'],
  changes: ['change', 'changes'],
  rules: ['CSS rule', 'CSS rules'],
};

export function formatCount(
  n: number,
  noun: CountNoun,
  lang: Language = currentLanguage
): string {
  if (lang === 'en') {
    const [one, other] = EN_NOUNS[noun];
    return `${n} ${Math.abs(n) === 1 ? one : other}`;
  }
  const [one, few, many] = UK_NOUNS[noun];
  return `${n} ${pluralUk(n, one, few, many)}`;
}

/**
 * Formats stored relative timestamp strings like "Щойно" / "Сьогодні, 14:20"
 * so existing cached items dynamically reflect the active UI language.
 */
export function localizeStoredTimestamp(value: string, lang: Language = currentLanguage): string {
  if (!value) return translate('common.justNow', undefined, lang);
  const trimmed = value.trim();
  if (trimmed === 'Щойно' || trimmed === 'Just now') {
    return translate('common.justNow', undefined, lang);
  }
  const todayUk = trimmed.match(/^Сьогодні,\s*(.+)$/);
  if (todayUk) {
    return translate('common.todayAt', { time: todayUk[1] }, lang);
  }
  const todayEn = trimmed.match(/^Today,\s*(.+)$/);
  if (todayEn) {
    return translate('common.todayAt', { time: todayEn[1] }, lang);
  }
  return value;
}

export function localizeStoredChatTitle(title: string, lang: Language = currentLanguage): string {
  if (title === 'Новий чат' || title === 'New chat') {
    return translate('sidebar.newChat', undefined, lang);
  }
  return title;
}

interface I18nContextValue {
  lang: Language;
  setLang: (lang: Language) => void;
  t: (key: TranslationKey, params?: Record<string, string | number>) => string;
  fc: (n: number, noun: CountNoun) => string;
}

const I18nContext = createContext<I18nContextValue | null>(null);

export function I18nProvider({ children }: { children: ReactNode }) {
  const [lang, setLangState] = useState<Language>(readInitialLanguage);

  const setLang = useCallback((next: Language) => {
    setCurrentLang(next);
    setLangState(next);
  }, []);

  useEffect(() => {
    setCurrentLang(lang);
  }, [lang]);

  const t = useCallback(
    (key: TranslationKey, params?: Record<string, string | number>) => translate(key, params, lang),
    [lang]
  );

  const fc = useCallback((n: number, noun: CountNoun) => formatCount(n, noun, lang), [lang]);

  const value = useMemo(() => ({ lang, setLang, t, fc }), [lang, setLang, t, fc]);

  return <I18nContext.Provider value={value}>{children}</I18nContext.Provider>;
}

export function useI18n(): I18nContextValue {
  const ctx = useContext(I18nContext);
  if (!ctx) {
    return {
      lang: currentLanguage,
      setLang: setCurrentLang,
      t: (key, params) => translate(key, params, currentLanguage),
      fc: (n, noun) => formatCount(n, noun, currentLanguage),
    };
  }
  return ctx;
}
