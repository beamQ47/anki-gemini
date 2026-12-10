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

export function isQuotaModelReason(reason: string | null | undefined): boolean {
  const norm = (reason || '').trim().toLowerCase();
  return norm === '429 квота' || norm === '429 quota';
}

export function localizeQuotaHint(hint: string, lang: Language = currentLanguage): string {
  if (!hint) return hint;
  if (lang === 'en') {
    return hint.replace(/\/д(?=\s|$|·)/g, '/d');
  }
  return hint.replace(/\/d(?=\s|$|·)/g, '/д');
}

export function localizeModelReason(
  reason: string | null | undefined,
  lang: Language = currentLanguage
): string {
  if (!reason) return '';
  const trimmed = reason.trim();
  if (!trimmed) return '';
  const lower = trimmed.toLowerCase();

  if (lower === '503/перевантаження' || lower === '503/overloaded') {
    return translate('process.reason.overload', undefined, lang);
  }
  if (lower === '429 квота' || lower === '429 quota') {
    return translate('process.reason.quota429', undefined, lang);
  }
  if (lower === 'порожня відповідь' || lower === 'empty response') {
    return translate('process.reason.emptyResponse', undefined, lang);
  }
  if (lower === 'завеликий запит' || lower === 'request too large') {
    return translate('process.reason.payloadTooLarge', undefined, lang);
  }
  if (lower === '400 несумісність' || lower === '400 incompatible') {
    return translate('process.reason.incompat400', undefined, lang);
  }
  if (lower === 'не підтримує pdf' || lower === 'pdf not supported') {
    return translate('process.reason.noPdf', undefined, lang);
  }
  if (lower === 'не підтримує зображення' || lower === 'images not supported') {
    return translate('process.reason.noImage', undefined, lang);
  }
  if (lower === 'ліміт 16k tpm / файл' || lower === '16k tpm / file limit') {
    return translate('process.reason.gemmaLimit', undefined, lang);
  }
  if (lower === 'вимкнено користувачем' || lower === 'disabled by user') {
    return translate('process.disabledByUser', undefined, lang);
  }
  if (lower === 'config') {
    return translate('process.reason.configError', undefined, lang);
  }
  if (lower === 'auth') {
    return translate('process.reason.authError', undefined, lang);
  }
  if (lower === 'not_found') {
    return translate('process.reason.notFound', undefined, lang);
  }

  const timeoutMatch = trimmed.match(/^(?:таймаут|timeout)\s*(\d+)\s*(?:с|s)$/i);
  if (timeoutMatch) {
    return translate('process.reason.timeout', { sec: timeoutMatch[1] }, lang);
  }

  const stalledMatch = trimmed.match(/^(?:зависла без відповіді|stalled without response)\s*\((\d+)\s*(?:с|s)\)$/i);
  if (stalledMatch) {
    return translate('process.reason.stalled', { sec: stalledMatch[1] }, lang);
  }

  const payloadTokensMatch = trimmed.match(
    /^(?:завеликий запит|request too large)\s*\(~(\d+)\s*(?:ток\.|tok\.)\)$/i
  );
  if (payloadTokensMatch) {
    return translate('process.reason.payloadTooLargeTokens', { tokens: payloadTokensMatch[1] }, lang);
  }

  const apiKeyMatch = trimmed.match(/^(?:немає|missing)\s+([A-Z0-9_]+_API_KEY)$/i);
  if (apiKeyMatch) {
    return translate('process.reason.noApiKey', { key: apiKeyMatch[1] }, lang);
  }

  return trimmed;
}

const KNOWN_MODES = new Set(['universal', 'style', 'deck', 'import']);

function localizeModeLabel(rawMode: string, lang: Language): string {
  const clean = rawMode.trim().toLowerCase();
  if (KNOWN_MODES.has(clean)) {
    return translate(`process.tab.${clean}` as TranslationKey, undefined, lang);
  }
  if (clean === 'усі режими' || clean === 'all modes') {
    return translate('process.event.allModes', undefined, lang);
  }
  return rawMode;
}

export function localizeProcessEvent(
  message: string,
  lang: Language = currentLanguage
): string {
  if (!message) return message;
  const trimmed = message.trim();

  if (trimmed === 'Монітор процесів активовано. Черга моделей готова.') {
    return translate('process.event.monitorReady', undefined, lang);
  }
  if (trimmed === 'Генерацію скасовано за запитом користувача') {
    return translate('process.event.cancelledByUser', undefined, lang);
  }
  if (trimmed === 'Генерацію перервано користувачем') {
    return translate('process.event.interruptedByUser', undefined, lang);
  }

  const queueMatch = trimmed.match(/^Початок обробки: черга з (\d+) моделей$/);
  if (queueMatch) {
    return translate('process.event.queueStart', { count: queueMatch[1] }, lang);
  }

  const modeReqMatch = trimmed.match(/^Режим (universal|style|deck|import): запит до (.+?) \(([^)]+)\)$/);
  if (modeReqMatch) {
    return translate(
      'process.event.modeRequest',
      {
        mode: localizeModeLabel(modeReqMatch[1], lang),
        model: modeReqMatch[2],
        provider: modeReqMatch[3],
      },
      lang
    );
  }

  const skippedMatch = trimmed.match(/^(.+?): пропущено \((.+)\)(?: → перемикання на (.+))?$/);
  if (skippedMatch) {
    const base = translate(
      'process.event.modelSkipped',
      {
        model: skippedMatch[1],
        reason: localizeModelReason(skippedMatch[2], lang),
      },
      lang
    );
    return skippedMatch[3]
      ? base + translate('process.event.modelSwitch', { next: skippedMatch[3] }, lang)
      : base;
  }

  const overloadMatch = trimmed.match(/^(.+?): перевантаження(?: → перемикання на (.+))?$/);
  if (overloadMatch) {
    const base = translate('process.event.modelOverload', { model: overloadMatch[1] }, lang);
    return overloadMatch[2]
      ? base + translate('process.event.modelSwitch', { next: overloadMatch[2] }, lang)
      : base;
  }

  const truncatedMatch = trimmed.match(/^(.+?): відповідь обрізано \(MAX_TOKENS\)$/);
  if (truncatedMatch) {
    return translate('process.event.modelTruncated', { model: truncatedMatch[1] }, lang);
  }

  const reasonSwitchMatch = trimmed.match(/^(.+?): ([^→]+?)(?: → перемикання на (.+))?$/);
  if (reasonSwitchMatch) {
    const localizedReason = localizeModelReason(reasonSwitchMatch[2], lang);
    if (localizedReason !== reasonSwitchMatch[2].trim() || reasonSwitchMatch[3]) {
      const base = `${reasonSwitchMatch[1]}: ${localizedReason}`;
      return reasonSwitchMatch[3]
        ? base + translate('process.event.modelSwitch', { next: reasonSwitchMatch[3] }, lang)
        : base;
    }
  }

  const respondedMatch = trimmed.match(/^Модель (.+?) відповіла за (\d+) мс$/);
  if (respondedMatch) {
    return translate(
      'process.event.modelResponded',
      { model: respondedMatch[1], ms: respondedMatch[2] },
      lang
    );
  }

  const receivedMatch = trimmed.match(/^Відповідь отримано від (.+?) за (\d+) мс$/);
  if (receivedMatch) {
    return translate(
      'process.event.responseReceived',
      { model: receivedMatch[1], ms: receivedMatch[2] },
      lang
    );
  }

  const chainUpdatedMatch = trimmed.match(/^Оновлено ланцюжок моделей \(([^)]+)\)$/);
  if (chainUpdatedMatch) {
    return translate(
      'process.event.chainUpdated',
      { mode: localizeModeLabel(chainUpdatedMatch[1], lang) },
      lang
    );
  }

  const chainResetMatch = trimmed.match(/^Ланцюжок моделей \(([^)]+)\) скинуто на базовий пресет$/);
  if (chainResetMatch) {
    return translate(
      'process.event.chainReset',
      { mode: localizeModeLabel(chainResetMatch[1], lang) },
      lang
    );
  }

  const bgGenMatch = trimmed.match(/^Згенеровано фонове зображення стилю \((.+)\)$/);
  if (bgGenMatch) {
    return translate('process.event.bgGenerated', { model: bgGenMatch[1] }, lang);
  }

  const imgApiErrMatch = trimmed.match(/^Помилка Image API \((.+?)\): (.+)$/);
  if (imgApiErrMatch) {
    return translate(
      'process.event.imageApiError',
      { model: imgApiErrMatch[1], error: imgApiErrMatch[2] },
      lang
    );
  }

  const bgFailedAllMatch = trimmed.match(
    /^Не вдалося згенерувати фонове зображення стилю жодною моделлю \((.+)\)$/
  );
  if (bgFailedAllMatch) {
    return translate('process.event.bgFailedAll', { error: bgFailedAllMatch[1] }, lang);
  }

  const bgSkippedMatch = trimmed.match(/^Генерацію фонового зображення пропущено: (.+)$/);
  if (bgSkippedMatch) {
    return translate('process.event.bgSkipped', { reason: bgSkippedMatch[1] }, lang);
  }

  const importStyledMatch = trimmed.match(/^Перенесено (\d+) карток · підбір стилю$/);
  if (importStyledMatch) {
    return translate('process.event.importStyled', { count: importStyledMatch[1] }, lang);
  }

  const importDirectMatch = trimmed.match(/^Перенесено (\d+) карток 1-в-1 без LLM$/);
  if (importDirectMatch) {
    return translate('process.event.importDirect', { count: importDirectMatch[1] }, lang);
  }

  const batchImportMatch = trimmed.match(/^Батч-перенос (\d+)\/(\d+) · зібрано (\d+) карток$/);
  if (batchImportMatch) {
    return translate(
      'process.event.batchImport',
      { done: batchImportMatch[1], total: batchImportMatch[2], count: batchImportMatch[3] },
      lang
    );
  }

  const chunkGenMatch = trimmed.match(/^Генерація частини (\d+)\/(\d+) · зібрано (\d+) карток$/);
  if (chunkGenMatch) {
    return translate(
      'process.event.chunkGen',
      { done: chunkGenMatch[1], total: chunkGenMatch[2], count: chunkGenMatch[3] },
      lang
    );
  }

  const chunkRetryMatch = trimmed.match(
    /^Дозапит частини (\d+)\/(\d+) \(спроба (\d+)\) · зібрано (\d+) карток$/
  );
  if (chunkRetryMatch) {
    return translate(
      'process.event.chunkRetry',
      {
        done: chunkRetryMatch[1],
        total: chunkRetryMatch[2],
        attempt: chunkRetryMatch[3],
        count: chunkRetryMatch[4],
      },
      lang
    );
  }

  const contMatch = trimmed.match(/^Дозапит (\d+) · зібрано (\d+) карток$/);
  if (contMatch) {
    return translate(
      'process.event.continuation',
      { attempt: contMatch[1], count: contMatch[2] },
      lang
    );
  }

  const chunkDoneMatch = trimmed.match(/^Готово · зібрано (\d+) карток$/);
  if (chunkDoneMatch) {
    return translate('process.event.chunkDone', { count: chunkDoneMatch[1] }, lang);
  }

  const deckBatchMatch = trimmed.match(/^Колода «(.+?)»: батч (\d+)\/(\d+)$/);
  if (deckBatchMatch) {
    return translate(
      'process.event.deckBatch',
      { title: deckBatchMatch[1], done: deckBatchMatch[2], total: deckBatchMatch[3] },
      lang
    );
  }

  const deckProcessedMatch = trimmed.match(/^Оброблено (\d+)\/(\d+) карток$/);
  if (deckProcessedMatch) {
    return translate(
      'process.event.deckProcessed',
      { done: deckProcessedMatch[1], total: deckProcessedMatch[2] },
      lang
    );
  }

  return message;
}

const EXACT_BACKEND_ERRORS: Record<string, TranslationKey> = {
  'Колоду не знайдено': 'backend.err.deckNotFound',
  'Стиль не знайдено': 'backend.err.styleNotFound',
  'Картку не знайдено': 'backend.err.cardNotFound',
  'Задачу генерації не знайдено або термін зберігання вичерпано': 'backend.err.jobNotFound',
  'Медіафайл стилю не знайдено': 'backend.err.styleMediaNotFound',
  'Попередню версію колоди не знайдено': 'backend.err.prevDeckVersionNotFound',
  'Попередню версію стилю не знайдено': 'backend.err.prevStyleVersionNotFound',
  'Генерацію скасовано користувачем': 'backend.err.cancelledByUser',
  'Редагування колоди скасовано користувачем': 'backend.err.cancelledByUser',
  'Перенос скасовано користувачем': 'backend.err.cancelledByUser',
  'Генерацію зупинено': 'backend.err.generationStopped',
  'Клієнт відключився, задача продовжується у фоні': 'backend.err.clientDisconnected',
  'Хоча б одна модель у ланцюгу має бути увімкнена': 'backend.err.minOneModelEnabled',
  'Не вдалося зберегти колоду': 'backend.err.deckSaveFailed',
  'Не вдалося зберегти стиль': 'backend.err.styleSaveFailed',
  'Розмір фону перевищує 5 МБ': 'backend.err.bgTooLarge',
  'Підтримуються лише валідні зображення PNG, JPG або WEBP': 'backend.err.bgInvalidImage',
  'У вас немає активної Pro-підписки': 'backend.err.noActivePro',
  'Керувати або скасувати підписку Patreon можна в налаштуваннях членства Patreon.': 'backend.err.patreonManage',
  'Автопродовження Telegram Stars вимкнено. Доступ Pro зберігається до кінця оплаченого періоду.': 'backend.err.telegramAutoRenewOff',
  'Автопродовження підписки вимкнено.': 'backend.err.autoRenewOff',
  'Надішли файл або встав текст із готовими картками для переносу.': 'backend.err.importEmpty',
  'Підготував зміни стилю.': 'backend.err.stylePrepared',
  'Підготував зміни для колоди.': 'backend.err.deckPrepared',
  'Не налаштовано жодного API-ключа (GEMINI_API_KEY, GROQ_API_KEY або OPENROUTER_API_KEY). Додай хоча б один ключ у файл .env і перезапусти сервер.': 'backend.err.noApiKeys',
};

const BG_GEN_WARNING_UK =
  '⚠️ Не вдалося згенерувати фонову ілюстрацію через Image API (перевірте квоту/ліміти моделі в Моніторі процесів).';

export function localizeBackendMessage(
  message: string,
  lang: Language = currentLanguage
): string {
  if (!message || lang === 'uk') return message;
  const trimmed = message.trim();

  const exactKey = EXACT_BACKEND_ERRORS[trimmed];
  if (exactKey) {
    return translate(exactKey, undefined, lang);
  }

  if (trimmed.includes(BG_GEN_WARNING_UK)) {
    const localizedWarn = translate('backend.err.styleBgGenWarning', undefined, lang);
    if (trimmed === BG_GEN_WARNING_UK) return localizedWarn;
    return trimmed.replace(BG_GEN_WARNING_UK, localizedWarn);
  }

  const rateMatch = trimmed.match(/^Перевищено ліміт запитів\. Спробуй знову через (\d+) с\.$/);
  if (rateMatch) {
    return translate('backend.err.rateLimit', { sec: rateMatch[1] }, lang);
  }

  const quotaMatch = trimmed.match(
    /^Вичерпано місячний ліміт \((\d+)\/(\d+) генерацій\)\. Оновіть тариф до Pro або дочекайтеся скидання квоти\.$/
  );
  if (quotaMatch) {
    return translate('backend.err.monthlyQuota', { used: quotaMatch[1], limit: quotaMatch[2] }, lang);
  }

  const fileLargeMatch = trimmed.match(/^Файл завеликий для тарифу (\S+): максимум (\d+) МБ\.$/);
  if (fileLargeMatch) {
    return translate('backend.err.fileTooLarge', { plan: fileLargeMatch[1], mb: fileLargeMatch[2] }, lang);
  }

  const unsupportedFileMatch = trimmed.match(
    /^Файл «(.+?)» модель не прочитає\. Підтримуються: (.+?)\.$/
  );
  if (unsupportedFileMatch) {
    return translate(
      'backend.err.unsupportedFile',
      { name: unsupportedFileMatch[1], supported: unsupportedFileMatch[2] },
      lang
    );
  }

  const allUnavailMatch = trimmed.match(
    /^Усі моделі в ланцюжку зараз недоступні \(503\/таймаут\)\. Це тимчасове перевантаження безкоштовного tier\. Спробуй за кілька хвилин\. Остання помилка:\s*([\s\S]+)$/
  );
  if (allUnavailMatch) {
    return translate('backend.err.allModelsUnavailable', { error: allUnavailMatch[1] }, lang);
  }

  const freeQuotaMatch = trimmed.match(
    /^Безкоштовний ліміт доступних AI-моделей вичерпано\. Остання відповідь:\s*([\s\S]+?)\s*Ліміт оновлюється за добу — спробуй пізніше, перемкни ланцюжок моделей або надсилай матеріал частинами\.$/
  );
  if (freeQuotaMatch) {
    return translate('backend.err.freeQuotaExhausted', { error: freeQuotaMatch[1] }, lang);
  }

  const geminiErrMatch = trimmed.match(/^Помилка Gemini API:\s*([\s\S]+)$/);
  if (geminiErrMatch) {
    return translate('backend.err.geminiApiError', { error: geminiErrMatch[1] }, lang);
  }

  const aiErrMatch = trimmed.match(/^Помилка AI API:\s*([\s\S]+)$/);
  if (aiErrMatch) {
    return translate('backend.err.aiApiError', { error: aiErrMatch[1] }, lang);
  }

  const unknownModelMatch = trimmed.match(/^Невідома модель: (.+)$/);
  if (unknownModelMatch) {
    return translate('backend.err.unknownModel', { name: unknownModelMatch[1] }, lang);
  }

  const dupModelMatch = trimmed.match(/^Дублікат моделі в ланцюгу: (.+)$/);
  if (dupModelMatch) {
    return translate('backend.err.duplicateModel', { name: dupModelMatch[1] }, lang);
  }

  const unknownModeMatch = trimmed.match(/^Невідомий режим: (.+)$/);
  if (unknownModeMatch) {
    return translate('backend.err.unknownMode', { mode: unknownModeMatch[1] }, lang);
  }

  const tgCancelMatch = trimmed.match(/^Не вдалося вимкнути автопродовження в Telegram:\s*(.+)$/);
  if (tgCancelMatch) {
    return translate('backend.err.telegramCancelFailed', { error: tgCancelMatch[1] }, lang);
  }

  const rejectedUrlMatch = trimmed.match(
    /^Відхилено патч: модель використала заборонений зовнішній URL \((.+?)\)\. Спробуйте попросити вбудовану SVG-ілюстрацію\.$/
  );
  if (rejectedUrlMatch) {
    return translate('backend.err.styleRejectedUrl', { url: rejectedUrlMatch[1] }, lang);
  }

  const rejectedSelMatch = trimmed.match(
    /^Відхилено патч: селектор `(.+?)` не спрацює, бо поле «(.+?)» не має дочірнього `\.anki-field-name`\. Використовуйте `\.anki-question::before` або елемент у `front_html`\.$/
  );
  if (rejectedSelMatch) {
    return translate(
      'backend.err.styleRejectedSelector',
      { selector: rejectedSelMatch[1], field: rejectedSelMatch[2] },
      lang
    );
  }

  const patchNotFoundMatch = trimmed.match(
    /^Не вдалося точно застосувати патч \(не знайдено фрагмент: `([\s\S]+?)`\)\. Спробуйте уточнити запит\.$/
  );
  if (patchNotFoundMatch) {
    return translate('backend.err.stylePatchNotFound', { snippet: patchNotFoundMatch[1] }, lang);
  }

  const shellRejMatch = trimmed.match(/^Відхилено патч оболонки:\s*([\s\S]+)$/);
  if (shellRejMatch) {
    return translate('backend.err.styleShellRejected', { error: shellRejMatch[1] }, lang);
  }

  const tplRejMatch = trimmed.match(/^Відхилено патч шаблону:\s*([\s\S]+)$/);
  if (tplRejMatch) {
    return translate('backend.err.styleTemplateRejected', { error: tplRejMatch[1] }, lang);
  }

  return message;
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
