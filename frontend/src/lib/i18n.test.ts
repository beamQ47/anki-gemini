import test from 'node:test';
import assert from 'node:assert/strict';
import { uk } from './translations/uk';
import { en } from './translations/en';
import {
  formatCount,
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
