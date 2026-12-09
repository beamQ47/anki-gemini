/**
 * Main utilities export
 */

// UUID
export { newUuid, normalizeUuid, ensureUuid } from './uuid';

// Fields
export {
  DEFAULT_FIELD_NAMES,
  isPlainObject,
  sanitizeFieldNames,
  resolveFieldNames,
  migrateCard,
  isFieldEmpty,
  normalizeCards,
  cardEntries,
  deckFieldNames,
  canMergeCards
} from './fields';

// Math
export { normalizeMathDelimiters } from './math';

// Styles
export { sanitizeDeckStyles, type StyleItem, type DeckStyles } from './styles';

// Deck hierarchy
export {
  DECK_PATH_SEPARATOR,
  splitDeckPath,
  deckById,
  deckAncestors,
  deckPathString,
  isDescendantDeck,
  canMoveDeck,
  buildDeckTree,
  flattenDeckTree,
  deckParentOptions,
  duplicateSiblingTitle,
  parentTitleOf,
  materializeDeckPaths,
  type DeckNode,
  type FlattenedDeckRow
} from './deck';

// Export
export {
  buildExportPayload,
  buildSubtreeExportNodes,
  isExportIdentityReady,
  collectSubtreeIds,
  isSubtreeExportIdentityReady,
  type ExportCard,
  type ExportDeckNode,
  type ExportPayload
} from './export';