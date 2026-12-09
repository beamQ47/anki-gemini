export interface CardTemplate {
  name?: string;
  qfmt?: string;
  afmt?: string;
}

export interface Flashcard {
  id: string;
  values: Record<string, string>;
  fieldNames?: string[];
}

export interface DeckNode {
  id: string;
  parentId: string | null;
  title: string;
  cardCount: number;
  styleId: string;
  updatedAt: string;
  cards: Flashcard[];
  fieldNames?: string[];
  css?: string;
  templates?: CardTemplate[];
}

export interface CardStyle {
  id: string;
  name: string;
  description: string;
  accentHex: string;
  surfacePreview: 'editorial' | 'minimal' | 'academic' | 'contrast';
  cssSnippet: string;
  frontHtml?: string;
  backHtml?: string;
}

export type BrainMode = 'universal' | 'style' | 'deck' | 'import';

export interface StyleProposal {
  action: 'patch_style' | 'redesign_style' | 'create_style' | 'answer_only';
  style_id: string;
  style_name: string;
  original_css: string;
  proposed_css: string;
  original_front_html?: string;
  proposed_front_html?: string;
  original_back_html?: string;
  proposed_back_html?: string;
  original_qfmt: string;
  proposed_qfmt: string;
  original_afmt: string;
  proposed_afmt: string;
  fields: string[];
  diff_summary: string[];
}

export interface DeckOperation {
  op: 'update' | 'add' | 'delete';
  note_id?: string;
  fields?: Record<string, string>;
}

export interface DeckPreviewItem {
  op: 'update' | 'add' | 'delete';
  note_id: string | null;
  before: Record<string, string> | null;
  after: Record<string, string> | null;
}

export interface DeckProposal {
  deck_id: string;
  deck_title: string;
  field_names: string[];
  operations: DeckOperation[];
  preview_items: DeckPreviewItem[];
  updated: number;
  added: number;
  deleted: number;
}

export interface ChatMessage {
  id: string;
  role: 'user' | 'assistant';
  text: string;
  attachmentName?: string;
  timestamp: string;
  brainMode?: BrainMode;
  thoughts?: string;
  cards?: Flashcard[];
  modelUsed?: string;
  modelCss?: string;
  fieldNames?: string[];
  templates?: CardTemplate[];
  styleProposal?: StyleProposal;
  appliedStyleVersionId?: string;
  styleRolledBack?: boolean;
  deckProposal?: DeckProposal;
  appliedDeckVersionId?: string;
  deckRolledBack?: boolean;
  isError?: boolean;
  errorCode?: string;
  retryPrompt?: string;
}

export interface ChatSession {
  id: string;
  title: string;
  updatedAt: string;
  messages: ChatMessage[];
}

export interface ModelQuotaStatus {
  exhausted: boolean;
  reset_at: number;
  retry_after_sec: number;
  scope: 'minute' | 'day' | 'unknown';
  is_estimated: boolean;
}

export interface ModelChainEntry {
  id: string;
  name: string;
  tier: string;
  provider?: 'gemini' | 'groq' | 'openrouter';
  modelTier?: 'smart' | 'fast';
  state: 'ready' | 'active' | 'fallback' | 'skipped' | 'failed' | 'success';
  enabled?: boolean;
  reason?: string | null;
  latencyMs?: number;
  elapsedMs?: number;
  quotaStatus?: ModelQuotaStatus | null;
}

export interface ProcessEvent {
  id: string;
  time: string;
  message: string;
  level: 'info' | 'success' | 'warn';
}
