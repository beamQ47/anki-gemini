/**
 * Форматування технічних ID моделей у чисті, зрозумілі назви для користувача.
 * Повний технічний ID залишається в `title` (tooltip) для просунутих користувачів.
 */

import type { ModelQuotaStatus } from '../demo/types';
import { getCurrentLang, translate, type Language } from './i18n';

const EXACT_DISPLAY_NAMES: Record<string, string> = {
  'gemini-4-hydrogen': 'Gemini 4 Hydrogen',
  'gemini-3.8-flash': 'Gemini 3.8 Flash',
  'gemini-3.6-flash': 'Gemini 3.6 Flash',
  'gemini-3-flash-preview': 'Gemini 3 Flash',
  'gemini-robotics-er-2-preview': 'Gemini Robotics ER 2',
  'gemini-3.1-flash-lite': 'Gemini 3.1 Flash Lite',
  'gemini-3.5-flash-lite': 'Gemini 3.5 Flash Lite',
  'gemma-4-31b-it': 'Gemma 4 31B',
  'gemma-4-26b-a4b-it': 'Gemma 4 26B',
  'groq/openai/gpt-oss-120b': 'GPT-OSS 120B',
  'groq/openai/gpt-oss-20b': 'GPT-OSS 20B',
  'groq/llama-3.3-70b-versatile': 'Llama 3.3 70B',
  'groq/llama-3.1-8b-instant': 'Llama 3.1 8B Instant',
  'groq/qwen/qwen3.8-27b': 'Qwen 3.8 27B',
  'openrouter/nvidia/nemotron-3-ultra-550b-a55b:free': 'Nemotron 3 Ultra',
  'openrouter/google/gemma-4-31b-it:free': 'Gemma 4 31B',
  'openrouter/google/gemma-4-26b-a4b-it:free': 'Gemma 4 26B',
};

const KNOWN_UPPERCASE: Record<string, string> = {
  gpt: 'GPT',
  oss: 'OSS',
  vl: 'VL',
  er: 'ER',
  ai: 'AI',
  r1: 'R1',
  v3: 'V3',
  v2: 'V2',
};

const KNOWN_BRANDS: Record<string, string> = {
  gemini: 'Gemini',
  gemma: 'Gemma',
  llama: 'Llama',
  qwen: 'Qwen',
  deepseek: 'DeepSeek',
  nemotron: 'Nemotron',
  mistral: 'Mistral',
  mixtral: 'Mixtral',
  claude: 'Claude',
  kimi: 'Kimi',
  phi: 'Phi',
  command: 'Command',
  hydrogen: 'Hydrogen',
  flash: 'Flash',
  lite: 'Lite',
  ultra: 'Ultra',
  super: 'Super',
  pro: 'Pro',
  mini: 'Mini',
  nano: 'Nano',
  instant: 'Instant',
  scout: 'Scout',
  maverick: 'Maverick',
  lightning: 'Lightning',
  thinking: 'Thinking',
  robotics: 'Robotics',
};

const STRIP_SUFFIXES = [
  /:free$/i,
  /-instruct$/i,
  /-versatile$/i,
  /-preview$/i,
  /-it$/i,
  /-a\d+b$/i,
];

function formatToken(token: string): string {
  const lower = token.toLowerCase();
  if (KNOWN_UPPERCASE[lower]) return KNOWN_UPPERCASE[lower];
  if (KNOWN_BRANDS[lower]) return KNOWN_BRANDS[lower];
  // Розміри параметрів: 70b -> 70B, 31b -> 31B, 8b -> 8B
  if (/^\d+(\.\d+)?b$/i.test(token)) {
    return token.toUpperCase();
  }
  // Лінійки типу qwen3.8 -> Qwen 3.8, deepseek2.5 -> DeepSeek 2.5
  const brandWithVersion = lower.match(/^(qwen|llama|gemma|gemini|deepseek|phi|mistral)(\d+(?:\.\d+)?)$/);
  if (brandWithVersion) {
    const [, brand, ver] = brandWithVersion;
    return `${KNOWN_BRANDS[brand] || brand} ${ver}`;
  }
  if (/^\d/.test(token)) return token;
  return token.charAt(0).toUpperCase() + token.slice(1);
}

/**
 * Повертає чисту, людяну назву моделі без префіксів провайдера/вендора та технічних хвостів.
 */
export function formatModelDisplayName(modelId: string, lang: Language = getCurrentLang()): string {
  const raw = (modelId || '').trim();
  if (!raw) return translate('model.aiModel', undefined, lang);

  if (raw.toLowerCase() === 'openrouter/openrouter/free') {
    return translate('model.autoFree', undefined, lang);
  }

  const exact = EXACT_DISPLAY_NAMES[raw.toLowerCase()];
  if (exact) return exact;

  // Прибираємо провайдерний префікс і vendor (беремо сегмент після останнього '/')
  let core = raw.replace(/^(openrouter|groq)\//i, '');
  if (core.toLowerCase() === 'openrouter/free' || core.toLowerCase() === 'free') {
    return translate('model.autoFree', undefined, lang);
  }
  const slashIdx = core.lastIndexOf('/');
  if (slashIdx !== -1) {
    core = core.slice(slashIdx + 1);
  }

  // Прибираємо технічні суфікси
  let changed = true;
  while (changed) {
    changed = false;
    for (const re of STRIP_SUFFIXES) {
      const next = core.replace(re, '');
      if (next !== core) {
        core = next;
        changed = true;
      }
    }
  }

  const parts = core
    .split(/[-_]+/)
    .map((p) => p.trim())
    .filter((p) => p.length > 0 && !/^(0\d{3}|202\d\d*)$/.test(p));

  if (parts.length === 0) return raw;

  // Якщо модель типу "gpt" + "oss" -> "GPT-OSS"
  const formatted = parts.map(formatToken);
  const joined: string[] = [];
  for (let i = 0; i < formatted.length; i += 1) {
    if (formatted[i] === 'GPT' && formatted[i + 1] === 'OSS') {
      joined.push('GPT-OSS');
      i += 1;
    } else {
      joined.push(formatted[i]);
    }
  }
  return joined.join(' ');
}

/**
 * Короткий людяний опис можливостей моделі для каталогу вибору.
 */
export function formatModelCapabilities(
  opts: {
    supportsPdf?: boolean;
    supportsVision?: boolean;
  },
  lang: Language = getCurrentLang()
): string {
  if (opts.supportsPdf && opts.supportsVision) return translate('model.capPdfPhotoText', undefined, lang);
  if (opts.supportsVision) return translate('model.capPhotoText', undefined, lang);
  return translate('model.capText', undefined, lang);
}

/**
 * Компактне форматування зворотного відліку до відновлення квоти ('45 с', '12 хв 5 с', '3 год 15 хв').
 */
export function formatQuotaCountdown(
  remainingSec: number,
  lang: Language = getCurrentLang()
): string {
  const safeSec = Math.max(1, Math.ceil(remainingSec));
  if (safeSec < 60) {
    return translate('process.quota.unitSec', { n: safeSec }, lang);
  }
  if (safeSec < 3600) {
    const mins = Math.floor(safeSec / 60);
    const secs = safeSec % 60;
    const minStr = translate('process.quota.unitMin', { n: mins }, lang);
    if (safeSec < 600 && secs > 0) {
      return `${minStr} ${translate('process.quota.unitSec', { n: secs }, lang)}`;
    }
    return minStr;
  }
  const hours = Math.floor(safeSec / 3600);
  const mins = Math.floor((safeSec % 3600) / 60);
  const hourStr = translate('process.quota.unitHour', { n: hours }, lang);
  if (mins > 0) {
    return `${hourStr} ${translate('process.quota.unitMin', { n: mins }, lang)}`;
  }
  return hourStr;
}

/**
 * Повертає людяний опис часу відновлення квоти та локальний годинник, або null, якщо квота вже відновилась.
 */
export function formatQuotaReset(
  quota: ModelQuotaStatus | null | undefined,
  nowMs: number = Date.now(),
  lang: Language = getCurrentLang()
): { label: string; shortCountdown: string; fullTitle: string } | null {
  if (!quota || !quota.exhausted) return null;
  const remainingSec = Math.ceil((quota.reset_at - nowMs) / 1000);
  if (remainingSec <= 0) return null;

  const rawCountdown = formatQuotaCountdown(remainingSec, lang);
  const approx = quota.is_estimated ? '≈ ' : '';
  const resetDate = new Date(quota.reset_at);
  const nowDate = new Date(nowMs);
  const hh = String(resetDate.getHours()).padStart(2, '0');
  const mm = String(resetDate.getMinutes()).padStart(2, '0');
  const clock = `${hh}:${mm}`;

  const isDifferentDay =
    resetDate.getFullYear() !== nowDate.getFullYear() ||
    resetDate.getMonth() !== nowDate.getMonth() ||
    resetDate.getDate() !== nowDate.getDate();

  let label: string;
  if (remainingSec < 120) {
    label = `${approx}${translate('process.quota.resetsIn', { time: rawCountdown }, lang)}`;
  } else if (isDifferentDay) {
    label = `${approx}${translate('process.quota.resetsTomorrowAt', { clock, time: rawCountdown }, lang)}`;
  } else {
    label = `${approx}${translate('process.quota.resetsAt', { clock, time: rawCountdown }, lang)}`;
  }

  const fullTitle = resetDate.toLocaleString(lang === 'uk' ? 'uk-UA' : 'en-US');
  return {
    label,
    shortCountdown: `${approx}${rawCountdown}`,
    fullTitle,
  };
}
