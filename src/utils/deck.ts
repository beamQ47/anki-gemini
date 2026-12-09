/**
 * Deck hierarchy utilities - ported from js/model.js
 */

import { normalizeUuid, newUuid } from './uuid';
import { isPlainObject } from './fields';
import { DEFAULT_FIELD_NAMES, deckFieldNames, normalizeCards } from './fields';

export const DECK_PATH_SEPARATOR = '::';
const DECK_TITLE_MAX = 80;

/** 'університет::математика::лекція1' -> ['університет', 'математика', 'лекція1']. */
export function splitDeckPath(value: unknown): string[] {
  if (typeof value !== 'string') return [];
  const out: string[] = [];
  for (const raw of value.split(DECK_PATH_SEPARATOR)) {
    const part = raw.replace(/^[\s:]+/, '').replace(/[\s:]+$/, '').trim();
    if (part) out.push(part.slice(0, DECK_TITLE_MAX));
  }
  return out;
}

export interface DeckNode {
  id: string;
  deck: Record<string, unknown>;
  children: DeckNode[];
}

export function deckById(decks: Record<string, unknown>[], id: unknown): Record<string, unknown> | null {
  const target = normalizeUuid(id);
  if (!target) return null;
  for (const deck of Array.isArray(decks) ? decks : []) {
    if (isPlainObject(deck) && normalizeUuid(deck.id) === target) return deck;
  }
  return null;
}

/**
 * Ланцюг батьків від кореня до прямого батька.
 *
 * Цикл (A -> B -> A) обривається.
 */
export function deckAncestors(
  deck: unknown,
  decks: Record<string, unknown>[]
): Array<{ id: string; title: string }> {
  const out: Array<{ id: string; title: string }> = [];
  const self = isPlainObject(deck) ? deck : deckById(decks, deck);
  if (!self) return out;

  const seen = new Set<string>();
  let current: Record<string, unknown> | null = self;
  while (isPlainObject(current)) {
    const parentId = normalizeUuid(current.parentId);
    if (!parentId || seen.has(parentId)) break;
    const parent = deckById(decks, parentId);
    if (!parent) break;
    seen.add(parentId);
    out.unshift({ id: parentId, title: String(parent.title || '').trim() || 'Без назви' });
    current = parent;
  }
  return out;
}

/** 'університет::математика::лекція1' — саме те, що Anki показує як назву. */
export function deckPathString(deck: unknown, decks: Record<string, unknown>[]): string {
  const own = isPlainObject(deck) ? String(deck.title || '').trim() : '';
  return [...deckAncestors(deck, decks).map((item) => item.title), own]
    .filter(Boolean)
    .join(DECK_PATH_SEPARATOR);
}

/** Чи лежить candidateId усередині гілки ancestorId. */
export function isDescendantDeck(
  candidateId: unknown,
  ancestorId: unknown,
  decks: Record<string, unknown>[]
): boolean {
  const ancestor = normalizeUuid(ancestorId);
  const candidate = normalizeUuid(candidateId);
  if (!ancestor || !candidate || ancestor === candidate) return false;

  const seen = new Set<string>();
  let current = deckById(decks, candidate);
  while (current) {
    const parentId = normalizeUuid(current.parentId);
    if (!parentId || seen.has(parentId)) return false;
    if (parentId === ancestor) return true;
    seen.add(parentId);
    current = deckById(decks, parentId);
  }
  return false;
}

/**
 * Чи можна перемістити колоду під newParentId.
 *
 * Три відмови: невідома колода, себе саму та власного нащадка.
 */
export function canMoveDeck(
  deckId: unknown,
  newParentId: unknown,
  decks: Record<string, unknown>[]
): boolean {
  const self = normalizeUuid(deckId);
  if (!self) return false;
  const parent = normalizeUuid(newParentId);
  if (!parent) return true;
  if (parent === self) return false;
  if (!deckById(decks, parent)) return false;
  return !isDescendantDeck(parent, self, decks);
}

/**
 * Дерево колод: вузли {deck, children}, відсортовано за назвою.
 *
 * Колода з неіснуючим батьком стає коренем, а не губиться.
 */
export function buildDeckTree(decks: Record<string, unknown>[]): DeckNode[] {
  const nodes = new Map<string, DeckNode>();
  for (const deck of Array.isArray(decks) ? decks : []) {
    if (!isPlainObject(deck)) continue;
    const id = normalizeUuid(deck.id);
    if (!id || nodes.has(id)) continue;
    nodes.set(id, { id, deck: { ...deck, id }, children: [] });
  }

  const chainOf = (startId: string): string[] | null => {
    const chain: string[] = [];
    const seen = new Set<string>([startId]);
    let current = nodes.get(startId);
    while (current) {
      const parentId = normalizeUuid(current.deck.parentId);
      if (!parentId || !nodes.has(parentId)) break;
      if (seen.has(parentId)) return null;
      seen.add(parentId);
      chain.push(parentId);
      current = nodes.get(parentId);
    }
    return chain;
  };

  const roots: DeckNode[] = [];
  for (const node of nodes.values()) {
    const chain = chainOf(node.id);
    const parentId = chain && chain.length ? chain[0] : null;
    if (parentId) nodes.get(parentId)?.children.push(node);
    else roots.push(node);
  }

  const sortNodes = (items: DeckNode[]): void => {
    items.sort((a, b) =>
      String(a.deck.title || '').localeCompare(String(b.deck.title || ''), 'uk', { numeric: true })
    );
    items.forEach((item) => sortNodes(item.children));
  };
  sortNodes(roots);
  return roots;
}

/**
 * Дерево -> плоский список рядків для розмітки: {deck, depth, hasChildren, expanded}.
 * Згорнуті гілки пропускаються разом із нащадками.
 */
export interface FlattenedDeckRow {
  deck: Record<string, unknown>;
  depth: number;
  hasChildren: boolean;
  expanded: boolean;
}

export function flattenDeckTree(
  decks: Record<string, unknown>[],
  collapsed: string[] | Set<string>
): FlattenedDeckRow[] {
  const closed = collapsed instanceof Set ? collapsed : new Set(collapsed || []);
  const out: FlattenedDeckRow[] = [];
  const walk = (nodes: DeckNode[], depth: number): void => {
    for (const node of nodes) {
      const hasChildren = node.children.length > 0;
      const expanded = !closed.has(node.id);
      out.push({ deck: node.deck, depth, hasChildren, expanded });
      if (hasChildren && expanded) walk(node.children, depth + 1);
    }
  };
  walk(buildDeckTree(decks), 0);
  return out;
}

/**
 * Список батьків для select: корінь + усі колоди, де заборонено
 * піднімати колоду під саму себе або під її нащадка.
 */
export function deckParentOptions(
  decks: Record<string, unknown>[],
  deckId: unknown
): Array<{ id: string | null; title: string; depth: number; disabled: boolean }> {
  const options = [{ id: null, title: '— Корінь —', depth: 0, disabled: false }];
  for (const row of flattenDeckTree(decks, new Set())) {
    const self = normalizeUuid(row.deck.id) === normalizeUuid(deckId);
    options.push({
      id: row.deck.id,
      title: String(row.deck.title || '').trim() || 'Без назви',
      depth: row.depth,
      disabled: self || !canMoveDeck(deckId, row.deck.id, decks)
    });
  }
  return options;
}

/**
 * Чи є вже колода з таким самим ім'ям серед братів і сестер.
 */
export function duplicateSiblingTitle(
  title: unknown,
  parentId: unknown,
  ignoreId: unknown,
  decks: Record<string, unknown>[]
): Record<string, unknown> | null {
  const wanted = String(title || '').trim().toLowerCase();
  if (!wanted) return null;
  const parent = normalizeUuid(parentId);
  const self = normalizeUuid(ignoreId);
  return (Array.isArray(decks) ? decks : []).find((deck) => {
    if (!isPlainObject(deck)) return false;
    if (normalizeUuid(deck.id) === self) return false;
    if (normalizeUuid(deck.parentId) !== parent) return false;
    return String(deck.title || '').trim().toLowerCase() === wanted;
  }) || null;
}

/** Назва батька для повідомлення; для кореня — «Корінь». */
export function parentTitleOf(parentId: unknown, decks: Record<string, unknown>[]): string {
  if (!parentId) return 'Корінь';
  const parent = (Array.isArray(decks) ? decks : []).find(
    (deck) => isPlainObject(deck) && normalizeUuid(deck.id) === normalizeUuid(parentId)
  );
  return parent ? (String(parent.title || '').trim() || 'Без назви') : 'Корінь';
}

/**
 * Назви з "::" у старих даних -> справжнє дерево.
 *
 * Повертає {decks, created, updated}.
 *   created — нові колоди-батьки; їх треба одразу зберегти.
 *   updated — наявні колоди, в яких розклали назву.
 */
export function materializeDeckPaths(decks: Record<string, unknown>[]): {
  decks: Record<string, unknown>[];
  created: Record<string, unknown>[];
  updated: Record<string, unknown>[];
} {
  const list = (Array.isArray(decks) ? decks : []).filter(isPlainObject);
  const out: Record<string, unknown>[] = [];
  const created: Record<string, unknown>[] = [];
  const updated: Record<string, unknown>[] = [];

  for (const deck of list) {
    const parts = splitDeckPath(deck.title);
    if (parts.length < 2) {
      out.push(deck);
      continue;
    }
    let parentId = normalizeUuid(deck.parentId);
    for (const title of parts.slice(0, -1)) {
      const existing = out.find((item) =>
        normalizeUuid(item.parentId) === parentId &&
        String(item.title || '').trim().toLowerCase() === title.toLowerCase()
      );
      if (existing) {
        parentId = normalizeUuid(existing.id) || '';
        continue;
      }
      const parent = {
        id: newUuid(),
        title,
        parentId,
        modelCss: '',
        templates: [],
        fieldNames: [...DEFAULT_FIELD_NAMES],
        cards: [],
        updatedAt: Number(deck.updatedAt) || Date.now()
      };
      out.push(parent);
      created.push(parent);
      parentId = parent.id;
    }
    const leaf = { ...deck, title: parts[parts.length - 1], parentId };
    out.push(leaf);
    updated.push(leaf);
  }

  return { decks: out, created, updated };
}