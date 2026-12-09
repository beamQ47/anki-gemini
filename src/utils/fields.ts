/**
 * Field utilities - ported from js/model.js
 */

export const DEFAULT_FIELD_NAMES = ['Front', 'Back', 'Extra'] as const;
const LEGACY_KEYS = ['front', 'back', 'extra'] as const;
const STRUCTURAL_KEYS = new Set(['id', 'createdAt', 'position', 'values', 'parentId', ...LEGACY_KEYS]);

export function isPlainObject(value: unknown): value is Record<string, unknown> {
  return Boolean(value) && typeof value === 'object' && !Array.isArray(value);
}

/** Прибирає порожні і дубльовані імена, зберігає порядок. */
export function sanitizeFieldNames(names: unknown): string[] {
  if (!Array.isArray(names)) return [];
  const seen = new Set<string>();
  const out: string[] = [];
  for (const raw of names) {
    if (typeof raw !== 'string') continue;
    const name = raw.trim();
    if (!name || seen.has(name)) continue;
    seen.add(name);
    out.push(name);
  }
  return out;
}

/** Імена полів усього набору: спершу явний список, потім ключі карток. */
export function resolveFieldNames(
  cards: unknown[],
  explicit: unknown
): string[] {
  const explicitNames = sanitizeFieldNames(explicit);
  if (explicitNames.length) return explicitNames;

  const seen = new Set<string>();
  for (const card of cards || []) {
    const values = isPlainObject(card)
      ? (isPlainObject(card.values) ? card.values : card)
      : null;
    if (!values) continue;
    for (const key of Object.keys(values)) {
      if (STRUCTURAL_KEYS.has(key)) continue;
      if (typeof key === 'string' && key.trim() && !seen.has(key)) seen.add(key);
    }
  }
  const derived = Array.from(seen);
  return derived.length ? derived : [...DEFAULT_FIELD_NAMES];
}

interface CardLike {
  id?: unknown;
  values?: Record<string, unknown>;
  createdAt?: unknown;
  front?: unknown;
  back?: unknown;
  extra?: unknown;
  [key: string]: unknown;
}

/**
 * Стара картка {front, back, extra} -> нова {id, values}.
 *
 * Якщо відомі імена полів колоди, старі три значення ставляться на них
 * ПОЗИЦІЙНО (front -> поле 1, back -> поле 2, extra -> поле 3).
 */
export function migrateCard(card: CardLike, fieldNames: string[]): {
  id: string | null;
  values: Record<string, string>;
  createdAt: number;
} | null {
  if (!isPlainObject(card)) return null;
  if (isPlainObject(card.values)) {
    return {
      id: normalizeUuid(card.id),
      values: { ...card.values } as Record<string, string>,
      createdAt: Number(card.createdAt) || Date.now()
    };
  }
  const target = sanitizeFieldNames(fieldNames);
  const slots = target.length
    ? target.slice(0, LEGACY_KEYS.length)
    : [...DEFAULT_FIELD_NAMES];

  const values: Record<string, string> = {};
  LEGACY_KEYS.forEach((legacyKey, index) => {
    if (card[legacyKey] !== undefined) values[slots[index]] = String(card[legacyKey] ?? '');
  });
  for (const key of Object.keys(card)) {
    if (STRUCTURAL_KEYS.has(key) || key in values) continue;
    values[key] = String(card[key] ?? '');
  }
  return {
    id: normalizeUuid(card.id),
    values,
    createdAt: Number(card.createdAt) || Date.now()
  };
}

const EMPTY_FIELD_PLACEHOLDERS = new Set([
  '—', '–', '-', '―', '‒',
  'немає', 'нема', 'відсутнє', 'відсутня', 'відсутній',
  'н/д', 'n/d', 'n/a', 'na', 'null', 'none',
  'не застосовується', 'немає даних', 'без позначення',
  '.', '…', '...',
]);

/**
 * Перевіряє, чи є поле порожнім або заповненим філером/тире/заглушкою від Gemini.
 */
export function isFieldEmpty(value: unknown): boolean {
  if (value === null || value === undefined) return true;
  const raw = String(value)
    .replace(/<[^>]*>/g, '')
    .replace(/&nbsp;/g, ' ')
    .replace(/[​-‍﻿ ]/g, '')
    .trim();
  if (!raw) return true;
  return EMPTY_FIELD_PLACEHOLDERS.has(raw) || EMPTY_FIELD_PLACEHOLDERS.has(raw.toLowerCase());
}

/**
 * Картки -> [{id, values, createdAt}], вирівняні під fieldNames.
 *
 * Порожні картки відкидаються, тому позиція у результаті НЕ збігається
 * з позицією у вхідних даних. Через це id дістається з об'єкта картки,
 * а не за індексом.
 */
export function normalizeCards(
  cards: unknown[],
  fieldNames: string[]
): Array<{ id: string | null; values: Record<string, string>; createdAt: number }> {
  if (!Array.isArray(cards)) return [];
  const names = resolveFieldNames(cards, fieldNames);
  const out: Array<{ id: string | null; values: Record<string, string>; createdAt: number }> = [];

  for (const raw of cards) {
    const migrated = migrateCard(raw, names);
    if (!migrated) continue;
    const values: Record<string, string> = {};
    let filled = false;
    for (let i = 0; i < names.length; i++) {
      const name = names[i];
      const value = migrated.values[name];
      // Формули нормалізуються тут, а не в розрізних місцях
      let text = value === undefined || value === null ? '' : normalizeMathDelimiters(String(value).trim());
      if (i > 0 && isFieldEmpty(text)) {
        text = '';
      }
      values[name] = text;
      if (text) filled = true;
    }
    if (!filled) continue;
    out.push({ id: migrated.id, values, createdAt: migrated.createdAt });
  }
  return out;
}

/** [[ім'я, значення], ...] у порядку fieldNames — для рендеру. */
export function cardEntries(card: unknown, fieldNames: string[]): [string, string][] {
  const values = isPlainObject(card) && isPlainObject(card.values) ? card.values : {};
  const names = sanitizeFieldNames(fieldNames).length
    ? sanitizeFieldNames(fieldNames)
    : Object.keys(values);
  return names.map((name) => [name, String(values[name] ?? '')]);
}

export function deckFieldNames(deck: { cards?: unknown[]; fieldNames?: unknown }): string[] {
  return resolveFieldNames(deck?.cards || [], deck?.fieldNames);
}

/** Чи можна покласти картки в цю колоду. */
export function canMergeCards(deckNames: unknown, incomingNames: unknown): boolean {
  const target = sanitizeFieldNames(deckNames);
  const incoming = sanitizeFieldNames(incomingNames);
  if (!incoming.length) return true;
  return target.length === incoming.length && target.every((name, i) => name === incoming[i]);
}