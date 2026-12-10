import test from 'node:test';
import assert from 'node:assert/strict';
import { uk } from './translations/uk';
import { en } from './translations/en';
import {
  formatCount,
  isQuotaModelReason,
  localizeBackendMessage,
  localizeModelReason,
  localizeProcessEvent,
  localizeQuotaHint,
  localizeStoredChatTitle,
  localizeStoredTimestamp,
  translate,
} from './i18n';
import { describeStyleCss } from './anki';
import { translateAuthError } from './api';
import { formatModelCapabilities, formatModelDisplayName, formatQuotaReset } from './modelDisplay';

test('UK and EN dictionaries have identical keys, non-empty values, and matching placeholders', () => {
  const ukKeys = Object.keys(uk).sort();
  const enKeys = Object.keys(en).sort();
  assert.deepEqual(enKeys, ukKeys);

  for (const key of ukKeys as Array<keyof typeof uk>) {
    assert.ok(uk[key].trim().length > 0, `Empty UK value for ${key}`);
    assert.ok(en[key].trim().length > 0, `Empty EN value for ${key}`);

    const ukPlaceholders = [...uk[key].matchAll(/\{(\w+)\}/g)].map((m) => m[1]).sort();
    const enPlaceholders = [...en[key].matchAll(/\{(\w+)\}/g)].map((m) => m[1]).sort();
    assert.deepEqual(enPlaceholders, ukPlaceholders, `Placeholder mismatch for key "${key}"`);
  }
});

test('formatCount handles Ukrainian and English pluralization rules', () => {
  assert.equal(formatCount(1, 'cards', 'uk'), '1 картка');
  assert.equal(formatCount(2, 'cards', 'uk'), '2 картки');
  assert.equal(formatCount(5, 'cards', 'uk'), '5 карток');
  assert.equal(formatCount(11, 'cards', 'uk'), '11 карток');
  assert.equal(formatCount(21, 'cards', 'uk'), '21 картка');
  assert.equal(formatCount(24, 'cards', 'uk'), '24 картки');

  assert.equal(formatCount(0, 'cards', 'en'), '0 cards');
  assert.equal(formatCount(1, 'cards', 'en'), '1 card');
  assert.equal(formatCount(2, 'cards', 'en'), '2 cards');
  assert.equal(formatCount(1, 'decks', 'en'), '1 deck');
  assert.equal(formatCount(3, 'decks', 'en'), '3 decks');
});

test('localized helpers return proper English strings when lang is en', () => {
  assert.equal(translate('auth.heading.login', undefined, 'en'), 'Welcome back');
  assert.equal(translate('auth.heading.login', undefined, 'uk'), 'З поверненням');
  assert.equal(describeStyleCss('', 'en'), 'Standard Anki styling');
  assert.equal(
    describeStyleCss('.card { background: #111111; color: #fff; }', 'en'),
    'Dark background · 1 CSS rule'
  );
  assert.equal(
    translateAuthError('Invalid login credentials', 'invalid_credentials', 'en'),
    'Invalid email or password.'
  );
  assert.equal(formatModelDisplayName('openrouter/openrouter/free', 'en'), 'Auto-select (Free)');
  assert.equal(
    formatModelCapabilities({ supportsPdf: true, supportsVision: true }, 'en'),
    'PDF · Photo · Text'
  );
  assert.equal(localizeStoredTimestamp('Щойно', 'en'), 'Just now');
  assert.equal(localizeStoredTimestamp('Сьогодні, 14:30', 'en'), 'Today, 14:30');
  assert.equal(localizeStoredChatTitle('Новий чат', 'en'), 'New chat');
});

test('formatQuotaReset formats seconds, minutes, hours, next day, estimated prefix, and expiry', () => {
  const baseNow = new Date(2026, 11, 8, 12, 0, 0).getTime();

  // Expired -> null
  assert.equal(
    formatQuotaReset(
      { exhausted: true, reset_at: baseNow - 1000, retry_after_sec: 1, scope: 'minute', is_estimated: false },
      baseNow,
      'uk'
    ),
    null
  );

  // Seconds (< 2m)
  const secUk = formatQuotaReset(
    { exhausted: true, reset_at: baseNow + 45_000, retry_after_sec: 45, scope: 'minute', is_estimated: false },
    baseNow,
    'uk'
  );
  assert.equal(secUk?.label, 'Відновиться через 45 с');

  const secEn = formatQuotaReset(
    { exhausted: true, reset_at: baseNow + 45_000, retry_after_sec: 45, scope: 'minute', is_estimated: true },
    baseNow,
    'en'
  );
  assert.equal(secEn?.label, '≈ Resets in 45s');

  // Minutes (>= 2m, same day)
  const minUk = formatQuotaReset(
    { exhausted: true, reset_at: baseNow + 15 * 60_000, retry_after_sec: 900, scope: 'minute', is_estimated: false },
    baseNow,
    'uk'
  );
  assert.equal(minUk?.label, 'Відновиться о 12:15 (через 15 хв)');

  // Next day (> 12h)
  const tomorrowEn = formatQuotaReset(
    { exhausted: true, reset_at: baseNow + 14 * 3600_000 + 15 * 60_000, retry_after_sec: 51300, scope: 'day', is_estimated: true },
    baseNow,
    'en'
  );
  assert.equal(tomorrowEn?.label, '≈ Resets tomorrow at 02:15 (in 14h 15m)');
});

test('localizeModelReason and isQuotaModelReason translate backend model reasons', () => {
  assert.equal(localizeModelReason('503/перевантаження', 'en'), '503/overloaded');
  assert.equal(localizeModelReason('503/перевантаження', 'uk'), '503/перевантаження');
  assert.equal(localizeModelReason('429 квота', 'en'), '429 quota');
  assert.equal(localizeModelReason('порожня відповідь', 'en'), 'empty response');
  assert.equal(localizeModelReason('таймаут 30с', 'en'), 'timeout 30s');
  assert.equal(localizeModelReason('зависла без відповіді (25с)', 'en'), 'stalled without response (25s)');
  assert.equal(localizeModelReason('завеликий запит (~12000 ток.)', 'en'), 'request too large (~12000 tok.)');
  assert.equal(localizeModelReason('немає GROQ_API_KEY', 'en'), 'missing GROQ_API_KEY');
  assert.equal(localizeModelReason('не підтримує PDF', 'en'), 'PDF not supported');
  assert.equal(localizeModelReason('не підтримує зображення', 'en'), 'images not supported');
  assert.equal(localizeModelReason('Вимкнено користувачем', 'en'), 'Disabled by user');
  assert.equal(localizeModelReason('config', 'en'), 'config error');
  assert.equal(localizeModelReason('auth', 'en'), 'API auth error');
  assert.equal(localizeModelReason('not_found', 'en'), 'model not found');

  assert.equal(isQuotaModelReason('429 квота'), true);
  assert.equal(isQuotaModelReason('429 quota'), true);
  assert.equal(isQuotaModelReason('503/перевантаження'), false);
});

test('localizeProcessEvent translates backend event log entries for English UI', () => {
  assert.equal(
    localizeProcessEvent('Монітор процесів активовано. Черга моделей готова.', 'en'),
    'Process monitor active. Model queue is ready.'
  );
  assert.equal(
    localizeProcessEvent('Початок обробки: черга з 4 моделей', 'en'),
    'Processing started: queue of 4 models'
  );
  assert.equal(
    localizeProcessEvent('Режим universal: запит до gemini-2.5-flash (gemini)', 'en'),
    'Cards mode: requesting gemini-2.5-flash (gemini)'
  );
  assert.equal(
    localizeProcessEvent('gemini-2.5-flash: перевантаження → перемикання на groq/gpt-oss-120b', 'en'),
    'gemini-2.5-flash: overloaded → switching to groq/gpt-oss-120b'
  );
  assert.equal(
    localizeProcessEvent('gemini-2.5-flash: пропущено (429 квота) → перемикання на groq/gpt-oss-120b', 'en'),
    'gemini-2.5-flash: skipped (429 quota) → switching to groq/gpt-oss-120b'
  );
  assert.equal(
    localizeProcessEvent('Модель gemini-2.5-flash відповіла за 876 мс', 'en'),
    'Model gemini-2.5-flash responded in 876 ms'
  );
  assert.equal(
    localizeProcessEvent('Оновлено ланцюжок моделей (style)', 'en'),
    'Model chain updated (Styles)'
  );
  assert.equal(
    localizeProcessEvent('Ланцюжок моделей (усі режими) скинуто на базовий пресет', 'en'),
    'Model chain (all modes) reset to default preset'
  );
  assert.equal(
    localizeProcessEvent('Генерацію скасовано за запитом користувача', 'en'),
    'Generation cancelled by user'
  );
});

test('localizeBackendMessage and localizeQuotaHint localize backend errors and hints without altering arbitrary text', () => {
  assert.equal(
    localizeBackendMessage('Перевищено ліміт запитів. Спробуй знову через 12 с.', 'en'),
    'Rate limit exceeded. Try again in 12s.'
  );
  assert.equal(
    localizeBackendMessage(
      'Вичерпано місячний ліміт (30/30 генерацій). Оновіть тариф до Pro або дочекайтеся скидання квоти.',
      'en'
    ),
    'Monthly quota exhausted (30/30 generations). Upgrade to Pro or wait for the quota reset.'
  );
  assert.equal(
    localizeBackendMessage('Файл завеликий для тарифу Free: максимум 8 МБ.', 'en'),
    'File is too large for the Free plan: max 8 MB.'
  );
  assert.equal(
    localizeBackendMessage(
      'Усі моделі в ланцюжку зараз недоступні (503/таймаут). Це тимчасове перевантаження безкоштовного tier. Спробуй за кілька хвилин. Остання помилка: 503 UNAVAILABLE',
      'en'
    ),
    'All models in the chain are currently unavailable (503/timeout). This is a temporary free-tier overload. Try again in a few minutes. Last error: 503 UNAVAILABLE'
  );
  assert.equal(localizeBackendMessage('Колоду не знайдено', 'en'), 'Deck not found');
  assert.equal(localizeBackendMessage('Стиль не знайдено', 'en'), 'Style not found');
  assert.equal(localizeBackendMessage('Колоду не знайдено', 'uk'), 'Колоду не знайдено');
  assert.equal(localizeBackendMessage('Довільна відповідь AI', 'en'), 'Довільна відповідь AI');

  assert.equal(localizeQuotaHint('250K TPM · 500/д', 'en'), '250K TPM · 500/d');
  assert.equal(localizeQuotaHint('16K TPM · 14.4K/d', 'uk'), '16K TPM · 14.4K/д');
});
