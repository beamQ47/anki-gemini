/**
 * Main application state and business logic.
 * Browser-only module.
 */

import type { Card, Deck, DeckStyles, Style, ChatMessage, Template } from './types';
import { resolveFieldNames, normalizeCards, sanitizeDeckStyles, migrateCard, sanitizeFieldNames } from './utils';
import { buildExportPayload, isSubtreeExportIdentityReady, collectSubtreeIds } from './utils/export';
import { newUuid } from './utils/uuid';
import { getApiUrl, escapeHtml, haptic } from './runtime';
import {
  elements,
  initElements,
  applyTheme,
  initTheme,
  syncThemeButton,
  showToast,
  updateMessageInput,
  STORAGE_KEY,
  MESSAGES_KEY,
  THEME_KEY,
  MAX_FILE_SIZE,
  ALLOWED_EXTENSIONS
} from './dom';

// API base URL - will be set from runtime
let API_BASE_URL = '';
try {
  API_BASE_URL = (typeof window !== 'undefined' && (window.ANKI_API_BASE_URL || window.API_BASE_URL)) ||
    (typeof location !== 'undefined' && new Set(['127.0.0.1', 'localhost', '::1']).has(location.hostname)
      ? ''
      : 'https://anki-ai-workspace.onrender.com') || '';
} catch {
  API_BASE_URL = '';
}

const desktopQuery = window.matchMedia('(min-width: 768px)');

// Application state
export const appState = {
  decks: [] as Deck[],
  messages: [] as ChatMessage[],
  activeChatId: null as string | null,
  chats: [] as Array<{ id: string; title: string; createdAt: number }>,
  currentUser: null as { id: string; email: string; name: string } | null,
  accessToken: null as string | null,
  attachment: null as File | null,
  activeAttachmentUrl: null as string | null,
  selectedGenerationStyle: null as string | null,
  editingCard: null as { deckId: string; card: Card } | null,
  editingDeckId: null as string | null,
  currentCardIndex: 0,
  lastSavedState: true,
  deckCardsCache: new Map<string, Card[]>(),
  previewCards: [] as Card[],
  previewIndex: 0,
  openModals: new Set<string>(),
  collapsedDecks: new Set<string>(),
  sidebarOpen: false,
  processDrawerOpen: false,
  styleEditorOpen: false,
  styleEditorEditingId: null as string | null,
  saveDeckMode: false,
  saveDeckTargetId: null as string | null,
  sidebarTab: 'decks' as 'decks' | 'styles',
  toastTimer: null as ReturnType<typeof setTimeout> | null,
  abortController: null as AbortController | null,
  generationInProgress: false,
  generationStartTime: 0,
  generationPromptSnippet: '',
  processMonitorState: {
    activeModel: 'gemini-flash-lite-latest',
    status: 'idle' as 'idle' | 'searching' | 'generating' | 'done' | 'error',
    currentStep: 0,
    steps: ['Підготовка запиту та контексту', 'Пошук вільної моделі в ланцюжку', 'Генерація контенту та карток', 'Валідація LaTeX і рендеринг'],
    runningSince: 0,
    eventLog: [] as string[],
    modelChain: [] as string[],
    lastLatency: 0,
    dbStatus: 'unknown'
  }
};

// Storage
export function loadDecks(): void {
  try {
    const stored = localStorage.getItem(STORAGE_KEY);
    if (stored) {
      const parsed = JSON.parse(stored);
      if (Array.isArray(parsed)) {
        appState.decks = parsed.map((deck: any) => ({
          ...deck,
          cards: normalizeCards(deck.cards || [], deck.fieldNames || []),
          styles: sanitizeDeckStyles(deck.styles, deck.modelCss || ''),
          fieldNames: sanitizeFieldNames(deck.fieldNames)
        }));
      }
    }
  } catch (error) {
    console.error('Failed to load decks:', error);
  }
}

export function saveDecks(): void {
  try {
    localStorage.setItem(STORAGE_KEY, JSON.stringify(appState.decks));
  } catch (error) {
    console.error('Failed to save decks:', error);
  }
}

export function loadMessages(): void {
  try {
    const stored = localStorage.getItem(MESSAGES_KEY);
    if (stored) {
      const parsed = JSON.parse(stored);
      if (Array.isArray(parsed)) {
        appState.messages = parsed;
      }
    }
  } catch (error) {
    console.error('Failed to load messages:', error);
  }
}

export function saveMessages(): void {
  try {
    localStorage.setItem(MESSAGES_KEY, JSON.stringify(appState.messages));
  } catch (error) {
    console.error('Failed to save messages:', error);
  }
}

// Deck operations
export function findDeck(deckId: string): Deck | undefined {
  return appState.decks.find(d => d.id === deckId);
}

export function getDeckCards(deckId: string): Card[] {
  const deck = findDeck(deckId);
  return deck?.cards || [];
}

export function getDeckFieldNames(deck: Deck): string[] {
  return resolveFieldNames(deck.cards || [], deck.fieldNames || []);
}

export function addDeck(deck: Partial<Deck>): Deck {
  const newDeck: Deck = {
    id: deck.id || newUuid(),
    parentId: deck.parentId || null,
    styleId: deck.styleId || null,
    title: deck.title || 'Моя колода',
    state: deck.state || 'draft',
    anki_deck_id: null,
    anki_model_id: null,
    model_name: '',
    field_names: deck.field_names || ['Front', 'Back', 'Extra'],
    css: deck.css || '',
    templates: deck.templates || [],
    styles: deck.styles || { activeId: '', items: [] },
    cards: [],
    created_at: new Date().toISOString(),
    updated_at: new Date().toISOString(),
    published_at: null
  };
  appState.decks.push(newDeck);
  saveDecks();
  return newDeck;
}

export function updateDeck(deckId: string, updates: Partial<Deck>): Deck | null {
  const index = appState.decks.findIndex(d => d.id === deckId);
  if (index === -1) return null;
  appState.decks[index] = { ...appState.decks[index], ...updates, updated_at: new Date().toISOString() };
  saveDecks();
  return appState.decks[index];
}

export function deleteDeck(deckId: string): boolean {
  const index = appState.decks.findIndex(d => d.id === deckId);
  if (index === -1) return false;
  appState.decks.splice(index, 1);
  saveDecks();
  return true;
}

// Card operations
export function addCard(deckId: string, values: Record<string, string>): Card | null {
  const deck = findDeck(deckId);
  if (!deck) return null;
  const fieldNames = getDeckFieldNames(deck);
  const card: Card = {
    id: newUuid(),
    values: { ...values },
    createdAt: Date.now()
  };
  deck.cards.push(card);
  saveDecks();
  return card;
}

export function updateCard(deckId: string, cardId: string, values: Record<string, string>): Card | null {
  const deck = findDeck(deckId);
  if (!deck) return null;
  const card = deck.cards.find(c => c.id === cardId);
  if (!card) return null;
  card.values = { ...values };
  saveDecks();
  return card;
}

export function deleteCard(deckId: string, cardId: string): boolean {
  const deck = findDeck(deckId);
  if (!deck) return false;
  const index = deck.cards.findIndex(c => c.id === cardId);
  if (index === -1) return false;
  deck.cards.splice(index, 1);
  saveDecks();
  return true;
}

// Style operations
export function getStyles(): Style[] {
  // This will be populated from server
  return [];
}

export function updateDeckStyle(deckId: string, style: DeckStyles): void {
  updateDeck(deckId, { styles: style });
}

// Export payload building
export function buildExportPayloadForDeck(deck: Deck): any {
  return buildExportPayload(deck, appState.decks);
}

export function isDeckExportReady(deck: Deck): boolean {
  return isSubtreeExportIdentityReady(deck, appState.decks);
}

export function getSubtreeDeckIds(deck: Deck): Set<string> {
  return collectSubtreeIds(deck, appState.decks);
}

// Initialize
export function initApp(): void {
  initElements();
  initTheme();
  loadDecks();
  loadMessages();
}

// Re-export DOM utilities for backward compatibility
export { elements, initElements, applyTheme, initTheme, syncThemeButton, showToast, updateMessageInput };