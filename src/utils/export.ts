/**
 * Export utilities - ported from js/model.js
 */

import { normalizeUuid, newUuid } from './uuid';
import { isPlainObject } from './fields';
import { deckFieldNames, normalizeCards } from './fields';
import { deckAncestors } from './deck';

export interface ExportCard {
  id: string | null;
  values: Record<string, string>;
}

export interface ExportDeckNode {
  deck_id: string;
  title: string;
  ancestors: Array<{ id: string; title: string }>;
  field_names: string[];
  css: string;
  templates: unknown[];
  cards: ExportCard[];
  style_id: string;
  style_name: string;
}

export interface ExportPayload {
  deck_id: string;
  title: string;
  ancestors: Array<{ id: string; title: string }>;
  field_names: string[];
  css: string;
  templates: unknown[];
  cards: ExportCard[];
  style_id: string;
  style_name: string;
  subtree: ExportDeckNode[];
}

/**
 * Тіло запиту на /api/export-deck.
 *
 * Важливо: функція НЕ вигадує id. Вона лише переносить наявні,
 * нормалізуючи старий префікс.
 */
export function buildExportPayload(
  deck: Record<string, unknown> | null,
  decks: Record<string, unknown>[]
): ExportPayload {
  const names = deckFieldNames(deck as { cards?: unknown[]; fieldNames?: unknown });
  const cards = normalizeCards((deck && deck.cards) || [], names);
  const rootId = normalizeUuid(deck && deck.id);
  const styleId = (deck && (deck.styleId as string)) || '';
  const styleName = (deck && (deck.style_name as string || deck.styleName as string)) || '';

  return {
    deck_id: rootId || '',
    title: String((deck && deck.title) || 'Моя колода').trim() || 'Моя колода',
    ancestors: deckAncestors(deck, decks).map((item) => ({ id: item.id, title: item.title })),
    field_names: names,
    css: String((deck && (deck.modelCss as string)) || ''),
    templates: Array.isArray(deck && deck.templates) ? deck.templates : [],
    cards: cards.map((card) => ({ id: normalizeUuid(card.id), values: card.values })),
    style_id: styleId,
    style_name: styleName,
    subtree: buildSubtreeExportNodes(deck, decks).filter((node) => node.deck_id !== rootId)
  };
}

/**
 * Вузли піддерева колоди, від кореня вниз, глибшиною в першу чергу.
 */
export function buildSubtreeExportNodes(
  deck: unknown,
  decks: Record<string, unknown>[]
): ExportDeckNode[] {
  const list = Array.isArray(decks) ? decks : [];
  const self = isPlainObject(deck) ? deck : deckById(list, deck);
  if (!self) return [];

  const out: ExportDeckNode[] = [];
  const seen = new Set<string>();
  const childrenOf = new Map<string, Record<string, unknown>[]>();
  for (const item of list) {
    const id = normalizeUuid(item && item.id);
    const parentId = normalizeUuid(item && item.parentId);
    if (!id || !parentId) continue;
    if (!childrenOf.has(parentId)) childrenOf.set(parentId, []);
    childrenOf.get(parentId)!.push(item);
  }

  const visit = (node: Record<string, unknown>): void => {
    const id = normalizeUuid(node && node.id);
    if (!id || seen.has(id)) return;
    seen.add(id);

    const names = deckFieldNames(node);
    const cards = normalizeCards((node && node.cards) || [], names);
    const styleId = (node && (node.styleId as string)) || '';
    const styleName = (node && (node.style_name as string || node.styleName as string)) || '';
    out.push({
      deck_id: id,
      title: String((node && node.title) || '').trim() || 'Моя колода',
      ancestors: deckAncestors(node, list).map((item) => ({ id: item.id, title: item.title })),
      field_names: names,
      css: String((node && (node.modelCss as string)) || ''),
      templates: Array.isArray(node && node.templates) ? node.templates : [],
      cards: cards.map((card) => ({ id: normalizeUuid(card.id), values: card.values })),
      style_id: styleId,
      style_name: styleName
    });

    for (const child of childrenOf.get(id) || []) visit(child);
  };

  visit(self);
  return out;
}

function deckById(list: Record<string, unknown>[], id: unknown): Record<string, unknown> | null {
  const target = normalizeUuid(id);
  if (!target) return null;
  for (const item of list) {
    if (isPlainObject(item) && normalizeUuid(item.id) === target) return item;
  }
  return null;
}

/**
 * Чи готова колода до експорту: у кожної картки є uuid.
 */
export function isExportIdentityReady(deck: Record<string, unknown> | null): boolean {
  if (!deck) return false;
  if (!normalizeUuid(deck.id)) return false;
  const cards = normalizeCards(deck.cards || [], deckFieldNames(deck));
  return cards.every((card) => Boolean(normalizeUuid(card.id)));
}

/**
 * id усіх колод піддерева, без самої колоди.
 */
export function collectSubtreeIds(
  deck: unknown,
  decks: Record<string, unknown>[]
): Set<string> {
  const out = new Set<string>();
  for (const node of buildSubtreeExportNodes(deck, decks)) {
    const id = normalizeUuid(node.deck_id);
    if (id) out.add(id);
  }
  return out;
}

/**
 * Чи в усьому піддереві картки мають стабільні id.
 */
export function isSubtreeExportIdentityReady(
  deck: unknown,
  decks: Record<string, unknown>[]
): boolean {
  const list = Array.isArray(decks) ? decks : [];
  const byId = new Map<string, Record<string, unknown>>();
  for (const item of list) {
    const id = normalizeUuid(item && item.id);
    if (id) byId.set(id, item);
  }
  for (const id of collectSubtreeIds(deck, list)) {
    const item = byId.get(id);
    if (item && !isExportIdentityReady(item)) return false;
  }
  return true;
}