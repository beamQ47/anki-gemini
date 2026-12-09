/**
 * Shared DOM elements and utilities.
 * Breaks circular dependency between runtime.ts and app.ts.
 */

import type { ChatMessage } from './types';

// DOM Elements
export const elements: Record<string, HTMLElement | null> = {
  sidebar: null,
  drawerBackdrop: null,
  openSidebarButton: null,
  closeSidebarButton: null,
  themeToggleButton: null,
  myDecksButton: null,
  deckListPanel: null,
  deckList: null,
  deckSummary: null,
  emptyDecksState: null,
  stylesNavButton: null,
  deckWindow: null,
  editorPanel: null,
  editorBackButton: null,
  editorDeckTitle: null,
  editorDeckPath: null,
  deckTabs: null,
  deckTabCards: null,
  deckTabStyle: null,
  deckTabSettings: null,
  deckCardsPane: null,
  deckStylePane: null,
  deckSettingsPane: null,
  deckSettingsCardCount: null,
  deckSettingsStyleName: null,
  deckSettingsPreviewButton: null,
  deckSettingsDownloadButton: null,
  editorCardSelect: null,
  previousCardButton: null,
  nextCardButton: null,
  editorCardPosition: null,
  editorFields: null,
  editorModelCss: null,
  deckStyleToggle: null,
  deckStylePanel: null,
  deckStyleChevron: null,
  editorStyleName: null,
  deckStyleNameInput: null,
  deckStyleList: null,
  createDeckStyleButton: null,
  openStylesButton: null,
  saveDeckStyleButton: null,
  styleModal: null,
  styleModalDeckName: null,
  styleList: null,
  styleEditorWrap: null,
  styleEditorName: null,
  styleEditorCss: null,
  saveStyleEditorButton: null,
  closeStyleModalButton: null,
  cancelStyleModalButton: null,
  newStyleName: null,
  createStyleButton: null,
  generationStylePicker: null,
  generationStyleButton: null,
  generationStyleLabel: null,
  generationStyleChevron: null,
  generationStyleList: null,
  saveCardButton: null,
  addCardButton: null,
  deleteCardButton: null,
  clearDeckButton: null,
  messages: null,
  chatSwitcherButton: null,
  activeChatTitle: null,
  chatPanel: null,
  chatList: null,
  newChatButton: null,
  chatForm: null,
  messageInput: null,
  sendButton: null,
  fileInput: null,
  attachButton: null,
  attachmentPreview: null,
  attachmentName: null,
  attachmentSize: null,
  removeAttachmentButton: null,
  deckModal: null,
  deckModalPanel: null,
  deckModalTitle: null,
  deckModalDescription: null,
  saveDeckOptionsWrap: null,
  saveDeckCount: null,
  toggleAllModalDecksButton: null,
  saveDeckSearch: null,
  clearSaveDeckSearchButton: null,
  saveDeckOptions: null,
  newDeckName: null,
  cancelDeckModalButton: null,
  confirmDeckModalButton: null,
  confirmDeckModalText: null,
  confirmModal: null,
  confirmModalTitle: null,
  confirmModalText: null,
  cancelConfirmButton: null,
  acceptConfirmButton: null,
  previewModal: null,
  previewCardStage: null,
  previewCardFront: null,
  previewCardBack: null,
  previewEmptyState: null,
  previewPosition: null,
  previewPrevButton: null,
  previewFlipButton: null,
  previewNextButton: null,
  toast: null,
  toastIcon: null,
  toastText: null,
  processDrawer: null,
  processDrawerBackdrop: null,
  processDrawerStateBadge: null,
  processDrawerSubtitle: null,
  processActiveModelBadge: null,
  processCurrentStatusText: null,
  processCurrentDetailsText: null,
  stepRequest: null,
  stepModelSearch: null,
  stepGeneration: null,
  stepDone: null,
  processControlCard: null,
  processRunningBadge: null,
  processControlIdleState: null,
  processControlActiveState: null,
  processActiveElapsed: null,
  processActivePromptSnippet: null,
  abortGenerationButton: null,
  processModelChainList: null,
  processModelChainCount: null,
  processEventLog: null,
  clearProcessLogButton: null,
  processLastLatency: null,
  sidebarProcessButton: null,
  sidebarProcessBadge: null,
  openProcessDrawerButton: null,
  closeProcessDrawerButton: null,
  processHeaderPing: null,
  processHeaderDot: null,
  sidebarAvatar: null,
  sidebarUserName: null,
  sidebarUserStatus: null,
  storageStatusDot: null,
  storageStatusText: null,
  logoutButton: null,
  headerUserName: null,
  headerUserStatus: null,
  headerAvatar: null,
  themeToggleButton: null
};

// Initialize DOM elements
export function initElements(): void {
  for (const key of Object.keys(elements)) {
    elements[key] = document.getElementById(key);
  }
}

// Theme handling
export function applyTheme(theme: 'light' | 'dark'): void {
  document.documentElement.setAttribute('data-theme', theme);
  localStorage.setItem('anki-ai-workspace-theme-v1', theme);
  syncThemeButton();
}

export function initTheme(): void {
  const stored = localStorage.getItem('anki-ai-workspace-theme-v1');
  if (stored === 'light' || stored === 'dark') {
    applyTheme(stored);
  } else if (window.matchMedia('(prefers-color-scheme: dark)').matches) {
    applyTheme('dark');
  }
}

export function syncThemeButton(): void {
  const theme = document.documentElement.getAttribute('data-theme');
  const isDark = theme === 'dark' || (!theme && window.matchMedia('(prefers-color-scheme: dark)').matches);
  const icon = elements.themeToggleButton?.querySelector('i');
  if (icon) {
    icon.setAttribute('data-lucide', isDark ? 'sun' : 'moon');
    if (typeof (window as any).lucide?.createIcons === 'function') {
      (window as any).lucide.createIcons();
    }
  }
}

// Toast notifications
export function showToast(message: string, type: 'success' | 'error' | 'warning' | 'info' = 'success'): void {
  const icons: Record<string, string> = {
    success: 'check-circle-2',
    error: 'alert-circle',
    warning: 'alert-triangle',
    info: 'info'
  };
  const colors: Record<string, string> = {
    success: 'text-emerald-500',
    error: 'text-red-500',
    warning: 'text-amber-500',
    info: 'text-app-link'
  };

  if (!elements.toast || !elements.toastIcon || !elements.toastText) return;

  elements.toastIcon.setAttribute('data-lucide', icons[type] || icons.success);
  elements.toastIcon.className = `h-4 w-4 shrink-0 ${colors[type] || colors.success}`;
  elements.toastText.textContent = message;

  elements.toast.classList.remove('hidden');
  elements.toast.classList.add('flex');

  const timer = (window as any).__toastTimer;
  if (timer) clearTimeout(timer);
  (window as any).__toastTimer = window.setTimeout(() => {
    elements.toast?.classList.add('hidden');
    elements.toast?.classList.remove('flex');
  }, 3000);
}

// Message input height adjustment
export function updateMessageInput(): void {
  const input = elements.messageInput as HTMLTextAreaElement | null;
  if (!input) return;
  input.style.height = 'auto';
  const maxHeight = Math.min(input.scrollHeight, 160);
  input.style.height = `${maxHeight}px`;
}

// Storage keys
export const STORAGE_KEY = 'anki-ai-workspace-decks-v1';
export const MESSAGES_KEY = 'anki-ai-workspace-messages-v1';
export const THEME_KEY = 'anki-ai-workspace-theme-v1';
export const MAX_FILE_SIZE = 8 * 1024 * 1024;
export const ALLOWED_EXTENSIONS = ['txt', 'md', 'csv', 'pdf', 'png', 'jpg', 'jpeg', 'webp', 'heic'];