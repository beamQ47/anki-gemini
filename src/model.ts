/**
 * Model module - re-exports all pure functions from utils
 * This maintains backward compatibility with existing code that expects window.Model
 */

import * as utils from './utils';

export const DEFAULT_FIELD_NAMES = utils.DEFAULT_FIELD_NAMES;
export const DECK_PATH_SEPARATOR = utils.DECK_PATH_SEPARATOR;
export const newUuid = utils.newUuid;
export const normalizeUuid = utils.normalizeUuid;
export const ensureUuid = utils.ensureUuid;
export const resolveFieldNames = utils.resolveFieldNames;
export const sanitizeFieldNames = utils.sanitizeFieldNames;
export const sanitizeDeckStyles = utils.sanitizeDeckStyles;
export const migrateCard = utils.migrateCard;
export const normalizeCards = utils.normalizeCards;
export const isFieldEmpty = utils.isFieldEmpty;
export const normalizeMathDelimiters = utils.normalizeMathDelimiters;
export const cardEntries = utils.cardEntries;
export const deckFieldNames = utils.deckFieldNames;
export const canMergeCards = utils.canMergeCards;
export const isExportIdentityReady = utils.isExportIdentityReady;
export const buildExportPayload = utils.buildExportPayload;
export const buildSubtreeExportNodes = utils.buildSubtreeExportNodes;
export const collectSubtreeIds = utils.collectSubtreeIds;
export const isSubtreeExportIdentityReady = utils.isSubtreeExportIdentityReady;
export const splitDeckPath = utils.splitDeckPath;
export const deckById = utils.deckById;
export const deckAncestors = utils.deckAncestors;
export const deckPathString = utils.deckPathString;
export const isDescendantDeck = utils.isDescendantDeck;
export const canMoveDeck = utils.canMoveDeck;
export const buildDeckTree = utils.buildDeckTree;
export const flattenDeckTree = utils.flattenDeckTree;
export const deckParentOptions = utils.deckParentOptions;
export const duplicateSiblingTitle = utils.duplicateSiblingTitle;
export const parentTitleOf = utils.parentTitleOf;
export const materializeDeckPaths = utils.materializeDeckPaths;

// Re-export types
export type { StyleItem, DeckStyles } from './utils/styles';
export type { DeckNode, FlattenedDeckRow } from './utils/deck';
export type { ExportCard, ExportDeckNode, ExportPayload } from './utils/export';

// For backward compatibility with existing HTML scripts
const Model = {
  DEFAULT_FIELD_NAMES,
  DECK_PATH_SEPARATOR,
  newUuid,
  normalizeUuid,
  ensureUuid,
  resolveFieldNames,
  sanitizeFieldNames,
  sanitizeDeckStyles,
  migrateCard,
  normalizeCards,
  isFieldEmpty,
  normalizeMathDelimiters,
  cardEntries,
  deckFieldNames,
  canMergeCards,
  isExportIdentityReady,
  buildExportPayload,
  buildSubtreeExportNodes,
  collectSubtreeIds,
  isSubtreeExportIdentityReady,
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
  materializeDeckPaths
};

if (typeof window !== 'undefined') {
  (window as any).Model = Model;
}

export default Model;