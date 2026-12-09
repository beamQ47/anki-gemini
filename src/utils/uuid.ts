/**
 * UUID utilities - ported from js/model.js
 */

const UUID_RE = /^\{?([0-9a-f]{8})-?([0-9a-f]{4})-?([0-9a-f]{4})-?([0-9a-f]{4})-?([0-9a-f]{12})\}?$/i;

/** UUID4 завжди у коректному вигляді, навіть без window.crypto.randomUUID. */
export function newUuid(): string {
  const c = typeof globalThis !== 'undefined' ? globalThis.crypto : null;
  if (c && typeof c.randomUUID === 'function') return c.randomUUID();

  const bytes = new Uint8Array(16);
  if (c && typeof c.getRandomValues === 'function') {
    c.getRandomValues(bytes);
  } else {
    for (let i = 0; i < 16; i++) bytes[i] = Math.floor(Math.random() * 256);
  }
  bytes[6] = (bytes[6] & 0x0f) | 0x40;
  bytes[8] = (bytes[8] & 0x3f) | 0x80;

  const hex = Array.from(bytes, (b) => b.toString(16).padStart(2, '0')).join('');
  return [
    hex.slice(0, 8), hex.slice(8, 12), hex.slice(12, 16),
    hex.slice(16, 20), hex.slice(20, 32)
  ].join('-');
}

/** Будь-який запис UUID -> канонічний, або null. Знімає старий 'card-'/'deck-'. */
export function normalizeUuid(value: unknown): string | null {
  if (typeof value !== 'string') return null;
  let text = value.trim();

  if (text.includes('-') && !UUID_RE.test(text)) {
    const tail = text.slice(text.indexOf('-') + 1);
    if (UUID_RE.test(tail)) text = tail;
  }

  const match = text.match(UUID_RE);
  return match ? match.slice(1, 6).join('-').toLowerCase() : null;
}

/** UUID або новий. Використовувати під час міграції старих даних. */
export function ensureUuid(value: unknown): string {
  return normalizeUuid(value) || newUuid();
}