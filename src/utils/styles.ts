/**
 * Style library utilities - ported from js/model.js
 */

import { newUuid } from './uuid';
import { isPlainObject } from './fields';

const MAX_STYLES = 30;
const MAX_STYLE_NAME = 60;
const MAX_STYLE_CSS = 20000;

export interface StyleItem {
  id: string;
  name: string;
  css: string;
}

export interface DeckStyles {
  activeId: string;
  items: StyleItem[];
}

/**
 * Бібліотека іменованих стилів колоди: {activeId, items: [{id, name, css}]}.
 *
 * Один стиль — один CSS на всі поля картки.
 *
 * fallbackCss потрібен для старих колод, збережених до появи бібліотеки:
 * з їхнього modelCss заводиться один стиль «Основний», інакше колода
 * лишилася б без жодного стилю, а її CSS — поза бібліотекою.
 */
export function sanitizeDeckStyles(
  styles: unknown,
  fallbackCss: string | null
): DeckStyles {
  const source = isPlainObject(styles) ? styles : {};
  const seen = new Set<string>();
  const items: StyleItem[] = [];
  const rawItems = Array.isArray(source.items) ? source.items : [];

  for (const item of rawItems) {
    if (items.length >= MAX_STYLES) break;
    if (!isPlainObject(item)) continue;
    const id = String(item.id ?? '').trim().slice(0, 64);
    if (!id || seen.has(id)) continue;
    seen.add(id);
    const name = String(item.name ?? '').trim().slice(0, MAX_STYLE_NAME);
    items.push({
      id,
      name: name || 'Стиль',
      css: String(item.css ?? '').slice(0, MAX_STYLE_CSS)
    });
  }

  if (!items.length) {
    const css = String(fallbackCss ?? '');
    if (css.trim()) items.push({ id: newUuid(), name: 'Основний', css });
  }

  const activeId = items.some(item => item.id === String(source.activeId ?? ''))
    ? String(source.activeId)
    : (items[0] ? items[0].id : '');

  return { activeId, items };
}