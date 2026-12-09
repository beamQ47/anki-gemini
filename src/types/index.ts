/**
 * Shared types between frontend and backend
 */

export interface Card {
  id: string;
  values: Record<string, string>;
  createdAt: number;
}

export interface Deck {
  id: string;
  parentId: string | null;
  styleId: string | null;
  title: string;
  state: 'draft' | 'published';
  anki_deck_id: number | null;
  anki_model_id: number | null;
  model_name: string;
  field_names: string[];
  css: string;
  templates: Template[];
  styles: DeckStyles;
  cards: Card[];
  created_at: string;
  updated_at: string;
  published_at: string | null;
}

export interface Template {
  name: string;
  qfmt: string;
  afmt: string;
}

export interface StyleItem {
  id: string;
  name: string;
  css: string;
}

export interface DeckStyles {
  activeId: string;
  items: StyleItem[];
}

export interface Style {
  id: string;
  user_id: string;
  name: string;
  css: string;
  created_at: string;
  updated_at: string;
}

export interface Note {
  id: string;
  deck_id: string;
  guid: string;
  field_values: Record<string, string>;
  position: number;
  created_at: string;
  updated_at: string;
}

export interface CardInput {
  id: string;
  values: Record<string, string>;
}

export interface DeckExportRequest {
  deck_id: string;
  title: string;
  ancestors: Array<{ id: string; title: string }>;
  field_names: string[];
  css: string;
  templates: Template[];
  cards: Array<{ id: string; values: Record<string, string> }>;
  style_id: string;
  style_name: string;
  subtree?: ExportDeckNode[];
}

export interface ExportDeckNode {
  deck_id: string;
  title: string;
  ancestors: Array<{ id: string; title: string }>;
  field_names: string[];
  css: string;
  templates: Template[];
  cards: Array<{ id: string; values: Record<string, string> }>;
  style_id: string;
  style_name: string;
}

export interface DeckSaveRequest {
  id: string;
  title: string;
  parent_id?: string | null;
  style_id?: string | null;
  field_names?: string[];
  css?: string;
  templates?: Template[];
  styles?: DeckStyles;
  cards?: Card[];
}

export interface StyleSaveRequest {
  name: string;
  css: string;
}

export interface NoteSaveRequest {
  deck_id?: string | null;
  cards: CardInput[];
}

export interface CardsReplaceRequest {
  cards: CardInput[];
}

export interface ChatMessage {
  role: 'user' | 'assistant';
  content: string;
}

export interface ChatRequest {
  messages: ChatMessage[];
  deck_id: string;
  style_id?: string;
  model?: string;
  temperature?: number;
  top_p?: number;
  max_tokens?: number;
}

export interface ChatResponse {
  cards: CardInput[];
  model_used: string;
  tokens: {
    input: number;
    output: number;
  };
}

export interface HealthResponse {
  status: 'ok';
  version: string;
}

export interface ConfigResponse {
  supabase_url: string;
  gemini_models: string[];
}