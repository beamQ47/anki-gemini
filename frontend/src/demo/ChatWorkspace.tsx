import { useEffect, useRef, useState } from 'react';
import {
  Activity,
  AlertCircle,
  ArrowUp,
  BookmarkPlus,
  Check,
  ChevronDown,
  Eye,
  FileText,
  Folder,
  Palette,
  PanelLeft,
  Paperclip,
  RefreshCw,
  RotateCw,
  Sparkles,
  Square,
  Undo2,
  X,
} from 'lucide-react';
import { MathText } from '../lib/math';
import { buildPreviewRender, cardEntries, isFieldEmpty, resolveFieldNames } from '../lib/anki';
import { localizeModelReason, localizeStoredChatTitle, localizeStoredTimestamp, translate, useI18n, type Language } from '../lib/i18n';
import { formatModelDisplayName } from '../lib/modelDisplay';
import { AnkiCardFrame } from './AnkiCardFrame';
import type {
  BrainMode,
  CardStyle,
  CardTemplate,
  ChatSession,
  DeckNode,
  DeckProposal,
  Flashcard,
  ModelChainEntry,
  StyleProposal,
} from './types';

const DEFAULT_MAX_UPLOAD_BYTES = 8 * 1024 * 1024;

interface ChatWorkspaceProps {
  isDark?: boolean;
  sidebarOpen: boolean;
  onOpenSidebar: () => void;
  chats: ChatSession[];
  activeChat: ChatSession;
  onSelectChat: (chatId: string) => void;
  styles: CardStyle[];
  selectedStyleId: string;
  onSelectStyle: (styleId: string) => void;
  brainMode: BrainMode;
  onChangeBrainMode: (mode: BrainMode) => void;
  decks: DeckNode[];
  targetDeckId: string;
  onSelectTargetDeck: (deckId: string) => void;
  targetStyleId: string;
  onSelectTargetStyle: (styleId: string) => void;
  onApplyStyleProposal: (msgId: string, proposal: StyleProposal) => void;
  onRollbackStyleProposal: (msgId: string, styleId: string, versionId?: string) => void;
  onApplyDeckProposal: (msgId: string, proposal: DeckProposal) => void;
  onRollbackDeckProposal: (msgId: string, deckId: string, versionId?: string) => void;
  busyProposalIds?: Record<string, boolean>;
  onOpenStylesModal: () => void;
  onOpenProcessDrawer: () => void;
  onOpenPreview: (
    cards: Flashcard[],
    startIndex?: number,
    modelCss?: string,
    fieldNames?: string[],
    templates?: CardTemplate[]
  ) => void;
  onOpenSaveModal: (cards: Flashcard[]) => void;
  onSendMessage: (text: string, attachmentName?: string, file?: File) => void;
  onCancelGeneration: () => void;
  onRetryMessage: (prompt: string, attachmentName?: string) => void;
  onNotify: (message: string) => void;
  isGenerating: boolean;
  generatingChatId?: string | null;
  activeModel?: string;
  generationElapsedMs?: number;
  liveThoughts?: string;
  modelChain?: ModelChainEntry[];
  isPhoneFrame?: boolean;
  maxUploadBytes?: number;
  onOpenBilling?: () => void;
}

function formatFileSize(bytes: number, lang: Language): string {
  if (bytes < 1024) return translate('common.bytes', { n: bytes }, lang);
  if (bytes < 1024 * 1024) return translate('common.kb', { n: (bytes / 1024).toFixed(1) }, lang);
  return translate('common.mb', { n: (bytes / (1024 * 1024)).toFixed(1) }, lang);
}

export function ChatWorkspace({
  isDark = false,
  sidebarOpen,
  onOpenSidebar,
  chats,
  activeChat,
  onSelectChat,
  styles,
  selectedStyleId,
  onSelectStyle,
  brainMode,
  onChangeBrainMode,
  decks,
  targetDeckId,
  onSelectTargetDeck,
  targetStyleId,
  onSelectTargetStyle,
  onApplyStyleProposal,
  onRollbackStyleProposal,
  onApplyDeckProposal,
  onRollbackDeckProposal,
  busyProposalIds = {},
  onOpenStylesModal,
  onOpenProcessDrawer,
  onOpenPreview,
  onOpenSaveModal,
  onSendMessage,
  onCancelGeneration,
  onRetryMessage,
  onNotify,
  isGenerating,
  generatingChatId = null,
  activeModel = 'gemini-3.1-flash-lite',
  generationElapsedMs = 0,
  liveThoughts = '',
  modelChain = [],
  isPhoneFrame = false,
  maxUploadBytes = DEFAULT_MAX_UPLOAD_BYTES,
  onOpenBilling,
}: ChatWorkspaceProps) {
  const { lang, t, fc } = useI18n();
  const [input, setInput] = useState('');
  const [attachmentFile, setAttachmentFile] = useState<File | null>(null);
  const [attachmentLabel, setAttachmentLabel] = useState<string | null>(null);
  const [attachmentLooksLikeCards, setAttachmentLooksLikeCards] = useState(false);
  const [fileError, setFileError] = useState<string | null>(null);
  const [chatMenuOpen, setChatMenuOpen] = useState(false);
  const [modeMenuOpen, setModeMenuOpen] = useState(false);
  const [styleMenuOpen, setStyleMenuOpen] = useState(false);
  const [deckMenuOpen, setDeckMenuOpen] = useState(false);
  const [expandedCardsMap, setExpandedCardsMap] = useState<Record<string, boolean>>({});
  const [flippedCardIds, setFlippedCardIds] = useState<Record<string, boolean>>({});
  const [proposalSideMap, setProposalSideMap] = useState<Record<string, 'after' | 'before'>>({});
  const [expandedDeckDiffMap, setExpandedDeckDiffMap] = useState<Record<string, boolean>>({});
  const [expandedThoughtsMap, setExpandedThoughtsMap] = useState<Record<string, boolean>>({});
  const [liveThoughtsOpen, setLiveThoughtsOpen] = useState(true);
  const scrollRef = useRef<HTMLDivElement | null>(null);
  const fileInputRef = useRef<HTMLInputElement | null>(null);
  const textareaRef = useRef<HTMLTextAreaElement | null>(null);

  const selectedStyle = styles.find((s) => s.id === selectedStyleId);
  const activeTargetStyle = styles.find((s) => s.id === (targetStyleId || selectedStyleId)) ?? styles[0];
  const activeTargetDeck = decks.find((d) => d.id === targetDeckId) ?? decks[0];

  useEffect(() => {
    if (scrollRef.current) {
      scrollRef.current.scrollTop = scrollRef.current.scrollHeight;
    }
  }, [activeChat.id, activeChat.messages.length, isGenerating]);

  useEffect(() => {
    const el = textareaRef.current;
    if (!el) return;
    el.style.height = 'auto';
    if (input) {
      el.style.height = `${Math.min(el.scrollHeight, 140)}px`;
    }
  }, [input]);

function looksLikeReadyCardsText(text: string): boolean {
  const src = text.trim();
  if (!src) return false;
  const headerMatches = src.match(/^\s*(?:КАРТКА|CARD)\s*(?:№|#)\s*\d+\b/gim);
  if (headerMatches && headerMatches.length >= 2) return true;
  const blocks = src.split(/^\s*---+\s*$/m).filter((b) => b.trim().length > 0);
  if (blocks.length >= 3) {
    const kvBlocks = blocks.filter((b) => {
      const kvLines = b.match(/^[A-Za-zА-Яа-яІіЇїЄєҐґ0-9 _\-/()]{2,40}:\s+\S/gm);
      return kvLines && kvLines.length >= 2;
    });
    if (kvBlocks.length >= 3) return true;
  }
  return false;
}

  const handleFileChange = (e: React.ChangeEvent<HTMLInputElement>) => {
    const file = e.target.files?.[0];
    e.target.value = '';
    if (!file) return;

    const maxBytes = maxUploadBytes > 0 ? maxUploadBytes : DEFAULT_MAX_UPLOAD_BYTES;
    const maxLimitLabel = translate('common.mb', { n: Math.max(1, Math.round(maxBytes / (1024 * 1024))) }, lang);
    if (file.size > maxBytes) {
      const msg = t('chat.fileTooLarge', {
        name: file.name,
        limit: maxLimitLabel,
        size: formatFileSize(file.size, lang),
      });
      setFileError(msg);
      onNotify(msg);
      return;
    }

    setFileError(null);
    setAttachmentFile(file);
    setAttachmentLabel(`${file.name} (${formatFileSize(file.size, lang)})`);
    setAttachmentLooksLikeCards(false);
    const isTextLike = /\.(txt|md|csv)$/i.test(file.name) || file.type.startsWith('text/');
    if (isTextLike) {
      file
        .slice(0, 64 * 1024)
        .text()
        .then((sample) => setAttachmentLooksLikeCards(looksLikeReadyCardsText(sample)))
        .catch(() => setAttachmentLooksLikeCards(false));
    }
  };

  const clearAttachment = () => {
    setAttachmentFile(null);
    setAttachmentLabel(null);
    setAttachmentLooksLikeCards(false);
    setFileError(null);
  };

  const inputLooksLikeCards =
    brainMode === 'universal' && (attachmentLooksLikeCards || looksLikeReadyCardsText(input));

  const handleSubmit = (e?: React.FormEvent) => {
    e?.preventDefault();
    const trimmed = input.trim();
    if ((!trimmed && !attachmentLabel) || isGenerating) return;
    const messageText =
      trimmed ||
      (brainMode === 'import'
        ? t('chat.defaultImportPrompt')
        : t('chat.defaultFilePrompt'));
    onSendMessage(messageText, attachmentLabel ?? undefined, attachmentFile ?? undefined);
    setInput('');
    clearAttachment();
  };

  const toggleInlineFlip = (cardId: string) => {
    setFlippedCardIds((prev) => ({ ...prev, [cardId]: !prev[cardId] }));
  };

  const isEmpty = activeChat.messages.length === 0;
  const canSend = Boolean(input.trim() || attachmentLabel);
  const brainModes = [
    { id: 'universal', label: t('chat.mode.universal') },
    { id: 'import', label: t('chat.mode.import') },
    { id: 'style', label: t('chat.mode.style') },
    { id: 'deck', label: t('chat.mode.deck') },
  ] as const;
  const currentModeLabel =
    brainModes.find((m) => m.id === brainMode)?.label ?? t('chat.mode.universal');

  return (
    <div className="flex-1 flex flex-col min-w-0 min-h-0 h-full overflow-hidden bg-[#F9F9F7] dark:bg-[#131314]">
      {/* Minimal Gemini/Claude top bar — 48px mobile, 56px desktop, zero duplicate profiles */}
      <header
        className={`h-12 sm:h-14 ${
          isPhoneFrame ? 'px-3' : 'px-3 sm:px-6'
        } flex items-center justify-between gap-2 shrink-0 border-b border-black/[0.05] dark:border-white/[0.05]`}
      >
        <div className="flex items-center gap-1.5 min-w-0">
          {!sidebarOpen && (
            <button
              type="button"
              onClick={onOpenSidebar}
              aria-label={t('sidebar.open')}
              className="p-2 text-[#71717A] dark:text-[#9AA0A6] hover:text-[#18181B] dark:hover:text-white hover:bg-black/[0.05] dark:hover:bg-white/[0.06] rounded-lg transition-colors shrink-0"
            >
              <PanelLeft className="w-4 h-4" aria-hidden="true" />
            </button>
          )}

          <div className="relative min-w-0">
            <button
              type="button"
              onClick={() => setChatMenuOpen((v) => !v)}
              className={`inline-flex items-center gap-1.5 px-2 py-1.5 text-sm font-medium text-[#18181B] dark:text-[#E8EAED] hover:bg-black/[0.04] dark:hover:bg-white/[0.05] rounded-lg transition-colors ${
                isPhoneFrame ? 'max-w-[190px]' : 'max-w-[170px] sm:max-w-[360px]'
              }`}
            >
              <span className="truncate">{localizeStoredChatTitle(activeChat.title, lang)}</span>
              <ChevronDown className="w-3.5 h-3.5 text-[#71717A] shrink-0" aria-hidden="true" />
            </button>

            {chatMenuOpen && (
              <>
                <div
                  className="fixed inset-0 z-20"
                  onClick={() => setChatMenuOpen(false)}
                  aria-hidden="true"
                />
                <div className="absolute left-0 mt-1.5 w-72 max-w-[calc(100vw-1.5rem)] z-30 bg-white dark:bg-[#1E1F22] border border-black/[0.08] dark:border-white/[0.08] rounded-xl shadow-lg py-1.5">
                  <div className="px-3 py-1.5 text-[11px] font-medium text-[#71717A] dark:text-[#8E929B]">
                    {t('chat.recentChats')}
                  </div>
                  {chats.map((chat) => (
                    <button
                      key={chat.id}
                      type="button"
                      onClick={() => {
                        onSelectChat(chat.id);
                        setChatMenuOpen(false);
                      }}
                      className={`w-full text-left px-3 py-2 text-xs flex flex-col gap-0.5 transition-colors ${
                        chat.id === activeChat.id
                          ? 'bg-black/[0.05] dark:bg-white/[0.07] text-[#18181B] dark:text-white font-medium'
                          : 'text-[#3F3F46] dark:text-[#C4C7CE] hover:bg-black/[0.03] dark:hover:bg-white/[0.04]'
                      }`}
                    >
                      <span className="truncate">{localizeStoredChatTitle(chat.title, lang)}</span>
                      <span className="text-[11px] text-[#71717A] dark:text-[#7B808A] tabular-nums">
                        {localizeStoredTimestamp(chat.updatedAt, lang)}
                      </span>
                    </button>
                  ))}
                </div>
              </>
            )}
          </div>
        </div>

        <div className="flex items-center gap-1 shrink-0">
          <button
            type="button"
            onClick={onOpenStylesModal}
            aria-label={t('chat.styles')}
            title={t('chat.styles')}
            className="inline-flex items-center gap-1.5 px-2.5 py-1.5 text-xs font-medium text-[#52525B] dark:text-[#B0B5BE] hover:text-[#18181B] dark:hover:text-white hover:bg-black/[0.04] dark:hover:bg-white/[0.06] rounded-lg transition-colors whitespace-nowrap"
          >
            <Palette className="w-3.5 h-3.5 shrink-0" aria-hidden="true" />
            {!isPhoneFrame && <span className="hidden sm:inline">{t('chat.styles')}</span>}
          </button>

          <button
            type="button"
            onClick={onOpenProcessDrawer}
            aria-label={t('chat.processes')}
            title={isGenerating ? t('chat.generating') : t('chat.processes')}
            className={`inline-flex items-center gap-1.5 px-2.5 py-1.5 text-xs font-medium rounded-lg transition-colors whitespace-nowrap ${
              isGenerating
                ? 'text-[#2563EB] dark:text-[#8AB4F8] bg-[#2563EB]/[0.08] dark:bg-[#8AB4F8]/[0.12]'
                : 'text-[#52525B] dark:text-[#B0B5BE] hover:text-[#18181B] dark:hover:text-white hover:bg-black/[0.04] dark:hover:bg-white/[0.06]'
            }`}
          >
            <Activity className="w-3.5 h-3.5 shrink-0" aria-hidden="true" />
            {!isPhoneFrame && (
              <span className="hidden sm:inline">
                {isGenerating ? t('chat.generating') : t('chat.processes')}
              </span>
            )}
          </button>
        </div>
      </header>

      {/* Centered reading axis (Claude / Gemini proportions: 820px max) */}
      <div
        ref={scrollRef}
        className={`flex-1 min-h-0 overflow-y-auto overscroll-contain ${isPhoneFrame ? 'px-3.5' : 'px-4 sm:px-6'}`}
      >
        <div
          className={`max-w-[820px] mx-auto ${
            isEmpty ? 'min-h-full flex flex-col justify-center ' : ''
          }${isPhoneFrame ? 'py-4' : 'py-4 sm:py-10'}`}
        >
          {isEmpty ? (
            <div className={`${isPhoneFrame ? 'py-2 space-y-5' : 'py-2 sm:pt-12 sm:pb-8 space-y-5 sm:space-y-10'}`}>
              <div className="space-y-2 sm:space-y-3 text-center">
                <h1
                  className={`font-serif font-medium tracking-tight text-[#18181B] dark:text-[#F1F3F4] ${
                    isPhoneFrame ? 'text-[23px] leading-[1.22]' : 'text-[24px] leading-[1.22] sm:text-4xl'
                  }`}
                >
                  {t('chat.heroTitle')}
                </h1>
                <p className="text-[13px] sm:text-sm leading-relaxed text-[#71717A] dark:text-[#9AA0A6] max-w-[320px] sm:max-w-md mx-auto">
                  {t('chat.heroSubtitle')}
                </p>
              </div>

              <div className={`grid gap-2 sm:gap-3 ${isPhoneFrame ? 'grid-cols-1' : 'grid-cols-1 sm:grid-cols-3'}`}>
                {[
                  {
                    title: t('chat.starter1.title'),
                    detail: t('chat.starter1.detail'),
                    prompt: t('chat.starter1.prompt'),
                  },
                  {
                    title: t('chat.starter2.title'),
                    detail: t('chat.starter2.detail'),
                    prompt: t('chat.starter2.prompt'),
                  },
                  {
                    title: t('chat.starter3.title'),
                    detail: t('chat.starter3.detail'),
                    prompt: t('chat.starter3.prompt'),
                  },
                ].map((item) => (
                  <button
                    key={item.title}
                    type="button"
                    onClick={() => onSendMessage(item.prompt)}
                    className="text-left px-3.5 py-2.5 sm:p-4 rounded-xl bg-white dark:bg-[#1C1D20] border border-black/[0.07] dark:border-white/[0.07] hover:border-black/[0.16] dark:hover:border-white/[0.15] transition-colors space-y-0.5 sm:space-y-1.5"
                  >
                    <div className="text-[13.5px] sm:text-sm font-medium text-[#18181B] dark:text-[#E8EAED]">
                      {item.title}
                    </div>
                    <div className="text-xs text-[#71717A] dark:text-[#8E929B] leading-snug sm:leading-relaxed line-clamp-1 sm:line-clamp-none">
                      {item.detail}
                    </div>
                  </button>
                ))}
              </div>
            </div>
          ) : (
            <div className="space-y-6 sm:space-y-9">
              {activeChat.messages.map((msg) => {
                if (msg.role === 'user') {
                  return (
                    <div key={msg.id} className="flex justify-end">
                      <div className="max-w-[86%] sm:max-w-[74%] rounded-2xl bg-[#EAEAE5] dark:bg-[#23252A] px-3.5 py-2.5 sm:px-4 sm:py-3 text-[14.5px] leading-relaxed text-[#18181B] dark:text-[#E8EAED] space-y-2 break-words">
                        {msg.attachmentName && (
                          <div className="inline-flex items-center gap-2 text-xs text-[#52525B] dark:text-[#A1A7B3] bg-black/[0.05] dark:bg-white/[0.06] px-2.5 py-1 rounded-lg max-w-full">
                            <FileText className="w-3.5 h-3.5 shrink-0" aria-hidden="true" />
                            <span className="truncate">{msg.attachmentName}</span>
                          </div>
                        )}
                        <p>{msg.text}</p>
                      </div>
                    </div>
                  );
                }

                if (msg.isError) {
                  return (
                    <div
                      key={msg.id}
                      className="rounded-xl p-4 bg-red-500/[0.06] dark:bg-red-500/[0.08] border border-red-500/20 flex flex-wrap items-center justify-between gap-3"
                    >
                      <div className="flex items-start gap-2.5 min-w-0">
                        <AlertCircle
                          className="w-4 h-4 text-red-600 dark:text-red-400 shrink-0 mt-0.5"
                          aria-hidden="true"
                        />
                        <div className="space-y-0.5">
                          <div className="text-xs font-medium text-red-700 dark:text-red-300">
                            {t('chat.generationFailed')}
                          </div>
                          <p className="text-xs text-[#52525B] dark:text-[#B0B5BE]">
                            {msg.text}
                          </p>
                        </div>
                      </div>
                      <div className="flex items-center gap-2 shrink-0">
                        {(msg.errorCode === 'monthly_quota_exceeded' || msg.errorCode === 'file_too_large') && onOpenBilling && (
                          <button
                            type="button"
                            onClick={onOpenBilling}
                            className="inline-flex items-center gap-1.5 px-3 py-1.5 text-xs font-semibold text-white bg-[#2563EB] hover:bg-[#1D4ED8] rounded-lg transition-colors whitespace-nowrap"
                          >
                            <Sparkles className="w-3.5 h-3.5" aria-hidden="true" />
                            <span>{t('chat.upgradeCta')}</span>
                          </button>
                        )}
                        {msg.retryPrompt && (
                          <button
                            type="button"
                            onClick={() => onRetryMessage(msg.retryPrompt!, msg.attachmentName)}
                            disabled={isGenerating}
                            className="inline-flex items-center gap-1.5 px-3 py-1.5 text-xs font-medium text-[#18181B] dark:text-[#E8EAED] bg-white dark:bg-[#23252A] border border-black/[0.09] dark:border-white/[0.09] hover:border-black/[0.18] dark:hover:border-white/[0.18] rounded-lg transition-colors whitespace-nowrap disabled:opacity-40"
                          >
                            <RefreshCw className="w-3.5 h-3.5" aria-hidden="true" />
                            <span>{t('chat.retry')}</span>
                          </button>
                        )}
                      </div>
                    </div>
                  );
                }

                const cards = msg.cards ?? [];
                const isExpanded = Boolean(expandedCardsMap[msg.id]);
                const visibleCards = isExpanded ? cards : cards.slice(0, 6);
                const hiddenCount = Math.max(0, cards.length - visibleCards.length);

                return (
                  <div key={msg.id} className="space-y-5">
                    {/* Calm editorial assistant prose */}
                    <div className="space-y-1.5">
                      <div className="flex flex-wrap items-center gap-x-2 gap-y-0.5 text-xs text-[#71717A] dark:text-[#8E929B]">
                        <span className="font-medium text-[#18181B] dark:text-[#E8EAED]">
                          Anki AI Workspace
                        </span>
                        {msg.modelUsed && (
                          <>
                            <span aria-hidden="true">·</span>
                            <span className="text-[11px]" title={msg.modelUsed}>
                              {formatModelDisplayName(msg.modelUsed, lang)}
                            </span>
                          </>
                        )}
                        <span aria-hidden="true">·</span>
                        <span className="tabular-nums">{msg.timestamp}</span>
                      </div>
                      {msg.thoughts && msg.thoughts.trim().length > 0 && (
                        <div className="max-w-[68ch] rounded-xl border border-black/[0.07] dark:border-white/[0.08] bg-black/[0.02] dark:bg-white/[0.025] overflow-hidden">
                          <button
                            type="button"
                            onClick={() =>
                              setExpandedThoughtsMap((prev) => ({
                                ...prev,
                                [msg.id]: !prev[msg.id],
                              }))
                            }
                            className="w-full px-3 py-2 flex items-center justify-between gap-2 text-xs text-[#52525B] dark:text-[#9AA0A6] hover:text-[#18181B] dark:hover:text-[#E8EAED] transition-colors"
                          >
                            <span className="inline-flex items-center gap-1.5 font-medium">
                              <Sparkles className="w-3 h-3 text-[#2563EB] dark:text-[#8AB4F8]" aria-hidden="true" />
                              <span>{t('chat.aiThoughts')}</span>
                            </span>
                            <ChevronDown
                              className={`w-3.5 h-3.5 transition-transform ${
                                expandedThoughtsMap[msg.id] ? 'rotate-180' : ''
                              }`}
                              aria-hidden="true"
                            />
                          </button>
                          {expandedThoughtsMap[msg.id] && (
                            <div className="px-3 pb-3 pt-1 border-t border-black/[0.05] dark:border-white/[0.06] text-xs leading-relaxed text-[#52525B] dark:text-[#9AA0A6] whitespace-pre-wrap max-h-64 overflow-y-auto">
                              {msg.thoughts}
                            </div>
                          )}
                        </div>
                      )}
                      <p className="text-[15px] leading-[1.68] text-[#27272A] dark:text-[#DADCE0] max-w-[68ch]">
                        {msg.text}
                      </p>
                    </div>

                    {/* Clean airy card grid — soft elevated surfaces, click to flip inline */}
                    {cards.length > 0 && (
                      <div className="space-y-3.5">
                        <div
                          className={`grid gap-3 ${
                            isPhoneFrame ? 'grid-cols-1' : 'grid-cols-1 sm:grid-cols-2'
                          }`}
                        >
                          {visibleCards.map((card, idx) => {
                            const flipped = Boolean(flippedCardIds[card.id]);
                            const cardFieldNames = msg.fieldNames?.length
                              ? msg.fieldNames
                              : resolveFieldNames([card], card.fieldNames);
                            const entries = cardEntries(card, cardFieldNames);
                            const nonEmptyEntries = entries.filter(([, val]) => !isFieldEmpty(val));
                            const frontEntry = entries[0] ?? [t('common.question'), ''];
                            const backEntries = nonEmptyEntries.slice(1);
                            const hasExtraFields = backEntries.length > 1;
                            return (
                              <button
                                key={card.id}
                                type="button"
                                onClick={() => toggleInlineFlip(card.id)}
                                className="group text-left rounded-xl p-4 sm:p-5 min-h-[124px] sm:min-h-[148px] flex flex-col justify-between gap-3.5 sm:gap-4 bg-white dark:bg-[#1B1C20] border border-black/[0.07] dark:border-white/[0.07] hover:border-[#2563EB]/40 dark:hover:border-[#8AB4F8]/35 transition-colors duration-150 focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-[#2563EB]"
                              >
                                <div className="flex items-center justify-between gap-2 text-[11px] text-[#71717A] dark:text-[#8E929B]">
                                  <span className="tabular-nums truncate">
                                    {flipped ? backEntries[0]?.[0] || t('common.answer') : frontEntry[0]} · {idx + 1}
                                  </span>
                                  <span className="inline-flex items-center gap-1 opacity-60 group-hover:opacity-100 transition-opacity shrink-0">
                                    <RotateCw className="w-3 h-3" aria-hidden="true" />
                                    <span>{flipped ? frontEntry[0] : t('common.answer')}</span>
                                  </span>
                                </div>

                                {flipped ? (
                                  <div className="space-y-2">
                                    {backEntries.length > 0 ? (
                                      backEntries.map(([fieldName, val], entryIdx) => {
                                        const isFormulaLike =
                                          /формул|formula|code|код|latex/i.test(fieldName);
                                        if (isFormulaLike) {
                                          return (
                                            <div key={fieldName} className="space-y-1">
                                              {hasExtraFields && (
                                                <div className="text-[10.5px] font-medium text-[#71717A] dark:text-[#8E929B]">
                                                  {fieldName}
                                                </div>
                                              )}
                                              <div className="font-mono text-xs text-[#2563EB] dark:text-[#8AB4F8] bg-[#2563EB]/[0.06] dark:bg-[#8AB4F8]/[0.09] px-2.5 py-1.5 rounded-md inline-block max-w-full break-words">
                                                <MathText text={val} />
                                              </div>
                                            </div>
                                          );
                                        }
                                        return (
                                          <div key={fieldName} className="space-y-0.5">
                                            {entryIdx > 0 && (
                                              <div className="text-[10.5px] font-medium text-[#71717A] dark:text-[#8E929B]">
                                                {fieldName}
                                              </div>
                                            )}
                                            <p
                                              className={`whitespace-pre-wrap ${
                                                entryIdx === 0
                                                  ? 'text-[13.5px] leading-relaxed text-[#27272A] dark:text-[#E8EAED]'
                                                  : 'text-xs leading-relaxed text-[#52525B] dark:text-[#9AA0A6]'
                                              }`}
                                            >
                                              <MathText text={val} />
                                            </p>
                                          </div>
                                        );
                                      })
                                    ) : (
                                      <p className="whitespace-pre-wrap text-[13.5px] leading-relaxed text-[#71717A] dark:text-[#8E929B]">
                                        <MathText text={frontEntry[1]} />
                                      </p>
                                    )}
                                  </div>
                                ) : (
                                  <div className="whitespace-pre-wrap font-serif text-[16px] leading-snug text-[#18181B] dark:text-[#F1F3F4]">
                                    <MathText text={frontEntry[1]} />
                                  </div>
                                )}

                                <div className="text-[11px] text-[#A1A1AA] dark:text-[#666B75] flex items-center justify-between">
                                  <span className="tabular-nums">
                                    {nonEmptyEntries.length > 2
                                      ? fc(nonEmptyEntries.length, 'fields')
                                      : t('chat.textCard')}
                                  </span>
                                  <span className="opacity-0 group-hover:opacity-100 transition-opacity text-[#2563EB] dark:text-[#8AB4F8]">
                                    {t('chat.clickToFlip')}
                                  </span>
                                </div>
                              </button>
                            );
                          })}
                        </div>

                        {/* Calm inline controls under the card deck */}
                        <div className="flex flex-col sm:flex-row sm:flex-wrap sm:items-center sm:justify-between gap-2.5 pt-1">
                          <div>
                            {hiddenCount > 0 ? (
                              <button
                                type="button"
                                onClick={() =>
                                  setExpandedCardsMap((prev) => ({ ...prev, [msg.id]: true }))
                                }
                                className="text-xs font-medium text-[#52525B] dark:text-[#9AA0A6] hover:text-[#18181B] dark:hover:text-white transition-colors tabular-nums"
                              >
                                {t('chat.showMoreCards', { hidden: fc(hiddenCount, 'cards'), total: cards.length })}
                              </button>
                            ) : cards.length > 6 ? (
                              <button
                                type="button"
                                onClick={() =>
                                  setExpandedCardsMap((prev) => ({ ...prev, [msg.id]: false }))
                                }
                                className="text-xs font-medium text-[#52525B] dark:text-[#9AA0A6] hover:text-[#18181B] dark:hover:text-white transition-colors"
                              >
                                {t('chat.collapseList')}
                              </button>
                            ) : null}
                          </div>

                          <div className="grid grid-cols-2 w-full sm:w-auto sm:flex items-center gap-2">
                            <button
                              type="button"
                              onClick={() =>
                                onOpenPreview(
                                  cards,
                                  0,
                                  msg.modelCss ??
                                    styles.find((s) => s.id === selectedStyleId)?.cssSnippet,
                                  msg.fieldNames ?? resolveFieldNames(cards),
                                  msg.templates
                                )
                              }
                              className="inline-flex items-center justify-center gap-1.5 px-3.5 py-2 text-xs font-medium text-[#18181B] dark:text-[#E8EAED] bg-white dark:bg-[#1E1F22] hover:bg-black/[0.04] dark:hover:bg-[#27292E] border border-black/[0.08] dark:border-white/[0.08] rounded-xl transition-colors whitespace-nowrap"
                            >
                              <Eye className="w-3.5 h-3.5 shrink-0" aria-hidden="true" />
                              <span className="truncate tabular-nums">{t('chat.previewCount', { count: cards.length })}</span>
                            </button>

                            <button
                              type="button"
                              onClick={() => onOpenSaveModal(cards)}
                              className="inline-flex items-center justify-center gap-1.5 px-4 py-2 text-xs font-semibold text-white bg-[#18181B] dark:bg-[#E8EAED] dark:text-[#131314] hover:bg-[#2563EB] dark:hover:bg-white rounded-xl transition-colors whitespace-nowrap"
                            >
                              <BookmarkPlus className="w-3.5 h-3.5 shrink-0" aria-hidden="true" />
                              <span className="truncate tabular-nums">{t('chat.saveToDeckCount', { count: cards.length })}</span>
                            </button>
                          </div>
                        </div>
                      </div>
                    )}

                    {/* Style Proposal preview card (Apply / Rollback) */}
                    {msg.styleProposal && (() => {
                      const prop = msg.styleProposal;
                      const previewSide = proposalSideMap[msg.id] ?? 'after';
                      const activeCss = previewSide === 'after' ? prop.proposed_css : prop.original_css;
                      const activeFrontHtml =
                        previewSide === 'after' ? prop.proposed_front_html : prop.original_front_html;
                      const activeBackHtml =
                        previewSide === 'after' ? prop.proposed_back_html : prop.original_back_html;
                      const activeQfmt = previewSide === 'after' ? prop.proposed_qfmt : prop.original_qfmt;
                      const activeAfmt = previewSide === 'after' ? prop.proposed_afmt : prop.original_afmt;
                      const propFields = prop.fields?.length ? prop.fields : [t('common.question'), t('common.answer')];
                      const sampleValues: Record<string, string> = {};
                      propFields.forEach((fname, fIdx) => {
                        if (fIdx === 0) sampleValues[fname] = t('deckEditor.sample.question');
                        else if (fIdx === 1) sampleValues[fname] = t('styles.sampleAnswerShort');
                        else sampleValues[fname] = t('deckEditor.sample.fallback', { field: fname });
                      });
                      const renderedSample = buildPreviewRender({
                        card: { id: 'style-prop-sample', fieldNames: propFields, values: sampleValues },
                        fieldNames: propFields,
                        templates: [{ name: t('deckEditor.preview'), qfmt: activeQfmt, afmt: activeAfmt }],
                        userCss: activeCss,
                        frontHtml: activeFrontHtml,
                        backHtml: activeBackHtml,
                      });
                      const isApplied = Boolean(msg.appliedStyleVersionId) && !msg.styleRolledBack;
                      const isBusy = Boolean(busyProposalIds[msg.id]);
                      return (
                        <div className="rounded-xl p-4 bg-white dark:bg-[#1B1C20] border border-black/[0.08] dark:border-white/[0.08] space-y-3">
                          <div className="flex flex-wrap items-center justify-between gap-2">
                            <div className="flex items-center gap-2 text-xs">
                              <Sparkles className="w-3.5 h-3.5 text-[#2563EB] dark:text-[#8AB4F8]" aria-hidden="true" />
                              <span className="font-semibold text-[#18181B] dark:text-[#F1F3F4]">
                                {t('chat.styleChangeTitle', { name: prop.style_name })}
                              </span>
                            </div>
                            <div className="inline-flex rounded-lg bg-black/[0.04] dark:bg-white/[0.06] p-0.5 text-[11px]">
                              <button
                                type="button"
                                onClick={() => setProposalSideMap((p) => ({ ...p, [msg.id]: 'after' }))}
                                className={`px-2.5 py-1 rounded-md transition-colors ${
                                  previewSide === 'after'
                                    ? 'bg-white dark:bg-[#2A2C32] text-[#18181B] dark:text-white font-medium shadow-xs'
                                    : 'text-[#71717A] dark:text-[#9AA0A6]'
                                }`}
                              >
                                {t('chat.after')}
                              </button>
                              <button
                                type="button"
                                onClick={() => setProposalSideMap((p) => ({ ...p, [msg.id]: 'before' }))}
                                className={`px-2.5 py-1 rounded-md transition-colors ${
                                  previewSide === 'before'
                                    ? 'bg-white dark:bg-[#2A2C32] text-[#18181B] dark:text-white font-medium shadow-xs'
                                    : 'text-[#71717A] dark:text-[#9AA0A6]'
                                }`}
                              >
                                {t('chat.before')}
                              </button>
                            </div>
                          </div>

                          {prop.diff_summary?.length > 0 && (
                            <ul className="text-[11px] font-mono text-[#52525B] dark:text-[#9AA0A6] bg-black/[0.025] dark:bg-white/[0.03] rounded-lg px-3 py-2 space-y-0.5">
                              {prop.diff_summary.slice(0, 4).map((d, i) => (
                                <li key={i} className="truncate">• {d}</li>
                              ))}
                            </ul>
                          )}

                          <div className="w-full rounded-lg overflow-hidden border border-black/[0.08] dark:border-white/[0.08]">
                            <AnkiCardFrame
                              html={renderedSample.backHtml || renderedSample.frontHtml}
                              css={activeCss}
                              nightMode={isDark}
                              virtualWidth={960}
                              title={t('chat.stylePreviewTitle', { name: prop.style_name })}
                              className="w-full h-[190px]"
                            />
                          </div>

                          <div className="flex flex-wrap items-center justify-between gap-2 pt-1">
                            <span className="text-[11px] text-[#71717A] dark:text-[#8E929B]">
                              {isApplied
                                ? t('chat.styleAppliedNote')
                                : msg.styleRolledBack
                                  ? t('chat.styleRolledBackNote')
                                  : t('chat.proposalPreviewNote')}
                            </span>
                            <div className="flex flex-wrap items-center gap-2">
                              {isApplied ? (
                                <>
                                  <span className="inline-flex items-center gap-1 px-2.5 py-1.5 text-xs font-medium text-emerald-600 dark:text-emerald-400">
                                    <Check className="w-3.5 h-3.5" aria-hidden="true" />
                                    {t('chat.applied')}
                                  </span>
                                  <button
                                    type="button"
                                    disabled={isBusy}
                                    onClick={() =>
                                      onRollbackStyleProposal(
                                        msg.id,
                                        prop.style_id,
                                        msg.appliedStyleVersionId
                                      )
                                    }
                                    className="inline-flex items-center gap-1.5 px-3 py-1.5 text-xs font-medium text-[#18181B] dark:text-[#E8EAED] bg-black/[0.05] dark:bg-white/[0.08] hover:bg-black/[0.09] dark:hover:bg-white/[0.14] rounded-xl transition-colors disabled:opacity-50 disabled:cursor-not-allowed"
                                  >
                                    <Undo2 className="w-3.5 h-3.5" aria-hidden="true" />
                                    {isBusy ? t('chat.rollingBack') : t('chat.rollback')}
                                  </button>
                                </>
                              ) : (
                                <button
                                  type="button"
                                  disabled={isBusy}
                                  onClick={() => onApplyStyleProposal(msg.id, prop)}
                                  className="inline-flex items-center gap-1.5 px-4 py-2 text-xs font-semibold text-white bg-[#18181B] dark:bg-[#E8EAED] dark:text-[#131314] hover:bg-[#2563EB] dark:hover:bg-white rounded-xl transition-colors disabled:opacity-50 disabled:cursor-not-allowed"
                                >
                                  <Check className="w-3.5 h-3.5" aria-hidden="true" />
                                  {isBusy ? t('chat.applying') : t('chat.applyToStyle')}
                                </button>
                              )}
                            </div>
                          </div>
                        </div>
                      );
                    })()}

                    {/* Deck Operations Proposal card (Apply / Rollback) */}
                    {msg.deckProposal && (() => {
                      const dProp = msg.deckProposal;
                      const isExpanded = Boolean(expandedDeckDiffMap[msg.id]);
                      const isApplied = Boolean(msg.appliedDeckVersionId) && !msg.deckRolledBack;
                      const isBusy = Boolean(busyProposalIds[msg.id]);
                      const visibleItems = isExpanded
                        ? dProp.preview_items
                        : dProp.preview_items.slice(0, 3);
                      return (
                        <div className="rounded-xl p-4 bg-white dark:bg-[#1B1C20] border border-black/[0.08] dark:border-white/[0.08] space-y-3">
                          <div className="flex flex-wrap items-center justify-between gap-2">
                            <div className="flex items-center gap-2 text-xs">
                              <Folder className="w-3.5 h-3.5 text-[#2563EB] dark:text-[#8AB4F8]" aria-hidden="true" />
                              <span className="font-semibold text-[#18181B] dark:text-[#F1F3F4]">
                                {t('chat.deckChangesTitle', { title: dProp.deck_title })}
                              </span>
                            </div>
                            <span className="text-[11px] text-[#71717A] dark:text-[#9AA0A6] tabular-nums">
                              {t('chat.deckChangesSummary', {
                                updated: dProp.updated,
                                added: dProp.added,
                                deleted: dProp.deleted,
                              })}
                            </span>
                          </div>

                          <div className="space-y-2">
                            {visibleItems.map((item, idx) => {
                              const firstField = dProp.field_names[0] || t('common.question');
                              const beforeTitle = item.before?.[firstField] || '';
                              const afterTitle = item.after?.[firstField] || '';
                              return (
                                <div
                                  key={`${item.note_id || 'new'}-${idx}`}
                                  className="rounded-lg p-2.5 bg-black/[0.025] dark:bg-white/[0.03] border border-black/[0.05] dark:border-white/[0.05] text-xs space-y-1"
                                >
                                  <div className="flex items-center justify-between text-[11px]">
                                    <span className="font-medium text-[#2563EB] dark:text-[#8AB4F8]">
                                      {item.op === 'update'
                                        ? t('chat.opUpdate')
                                        : item.op === 'add'
                                          ? t('chat.opAdd')
                                          : t('chat.opDelete')}
                                    </span>
                                  </div>
                                  {item.before && (
                                    <div className="text-[#71717A] dark:text-[#8E929B] line-through truncate">
                                      {t('chat.beforePrefix')} {beforeTitle || Object.values(item.before).filter(Boolean).join(' · ')}
                                    </div>
                                  )}
                                  {item.after && (
                                    <div className="text-[#18181B] dark:text-[#E8EAED] truncate">
                                      {t('chat.afterPrefix')} {afterTitle || Object.values(item.after).filter(Boolean).join(' · ')}
                                    </div>
                                  )}
                                </div>
                              );
                            })}
                          </div>

                          {dProp.preview_items.length > 3 && (
                            <button
                              type="button"
                              onClick={() =>
                                setExpandedDeckDiffMap((p) => ({ ...p, [msg.id]: !isExpanded }))
                              }
                              className="text-xs font-medium text-[#52525B] dark:text-[#9AA0A6] hover:text-[#18181B] dark:hover:text-white"
                            >
                              {isExpanded
                                ? t('chat.collapseChanges')
                                : t('chat.showMoreChanges', { count: fc(dProp.preview_items.length - 3, 'changes') })}
                            </button>
                          )}

                          <div className="flex flex-wrap items-center justify-between gap-2 pt-1">
                            <span className="text-[11px] text-[#71717A] dark:text-[#8E929B]">
                              {isApplied
                                ? t('chat.deckAppliedNote')
                                : msg.deckRolledBack
                                  ? t('chat.deckRolledBackNote')
                                  : t('chat.proposalPreviewNote')}
                            </span>
                            <div className="flex flex-wrap items-center gap-2">
                              {isApplied ? (
                                <>
                                  <span className="inline-flex items-center gap-1 px-2.5 py-1.5 text-xs font-medium text-emerald-600 dark:text-emerald-400">
                                    <Check className="w-3.5 h-3.5" aria-hidden="true" />
                                    {t('chat.applied')}
                                  </span>
                                  <button
                                    type="button"
                                    disabled={isBusy}
                                    onClick={() =>
                                      onRollbackDeckProposal(
                                        msg.id,
                                        dProp.deck_id,
                                        msg.appliedDeckVersionId
                                      )
                                    }
                                    className="inline-flex items-center gap-1.5 px-3 py-1.5 text-xs font-medium text-[#18181B] dark:text-[#E8EAED] bg-black/[0.05] dark:bg-white/[0.08] hover:bg-black/[0.09] dark:hover:bg-white/[0.14] rounded-xl transition-colors disabled:opacity-50 disabled:cursor-not-allowed"
                                  >
                                    <Undo2 className="w-3.5 h-3.5" aria-hidden="true" />
                                    {isBusy ? t('chat.rollingBack') : t('chat.rollback')}
                                  </button>
                                </>
                              ) : (
                                <button
                                  type="button"
                                  disabled={isBusy}
                                  onClick={() => onApplyDeckProposal(msg.id, dProp)}
                                  className="inline-flex items-center gap-1.5 px-4 py-2 text-xs font-semibold text-white bg-[#18181B] dark:bg-[#E8EAED] dark:text-[#131314] hover:bg-[#2563EB] dark:hover:bg-white rounded-xl transition-colors disabled:opacity-50 disabled:cursor-not-allowed"
                                >
                                  <Check className="w-3.5 h-3.5" aria-hidden="true" />
                                  {isBusy ? t('chat.applying') : t('chat.applyToDeck')}
                                </button>
                              )}
                            </div>
                          </div>
                        </div>
                      );
                    })()}
                  </div>
                );
              })}

              {isGenerating && (!generatingChatId || generatingChatId === activeChat.id) && (() => {
                const activeEntry =
                  modelChain.find((m) => m.state === 'active') ||
                  modelChain.find((m) => m.name === activeModel);
                const totalSec = Math.max(0, Math.round(generationElapsedMs / 1000));
                const modelSec =
                  activeEntry && (activeEntry.elapsedMs ?? 0) > 0
                    ? Math.max(1, Math.round((activeEntry.elapsedMs ?? 0) / 1000))
                    : totalSec;
                const showSplitTime = totalSec > 0 && modelSec > 0 && totalSec - modelSec >= 2;
                const failedChain = modelChain.filter(
                  (m) => m.state === 'failed' || m.state === 'skipped'
                );
                return (
                  <div className="space-y-3">
                    <div className="flex flex-wrap items-center justify-between gap-3">
                      <div className="space-y-0.5 min-w-0">
                        <div className="flex items-center gap-2 text-xs text-[#52525B] dark:text-[#B0B5BE]">
                          <span className="inline-block w-1.5 h-1.5 rounded-full bg-[#2563EB] dark:bg-[#8AB4F8] animate-pulse" />
                          <span>{t('chat.generatingResponse')}</span>
                          <span className="text-[11px] text-[#71717A] dark:text-[#8E929B] tabular-nums" title={activeModel}>
                            {showSplitTime
                              ? t('chat.splitTime', {
                                  model: formatModelDisplayName(activeModel, lang),
                                  modelSec,
                                  totalSec,
                                })
                              : t('chat.singleTime', {
                                  model: formatModelDisplayName(activeModel, lang),
                                  totalSec,
                                })}
                          </span>
                        </div>
                        {failedChain.length > 0 && (
                          <div className="text-[11px] text-amber-700 dark:text-amber-300/90 truncate">
                            {failedChain
                              .map((m) =>
                                m.reason
                                  ? `${formatModelDisplayName(m.name, lang)} (${localizeModelReason(m.reason, lang)})`
                                  : formatModelDisplayName(m.name, lang)
                              )
                              .join(' → ')}{' '}
                            → {formatModelDisplayName(activeModel, lang)}
                          </div>
                        )}
                      </div>
                      <button
                        type="button"
                        onClick={onCancelGeneration}
                        className="inline-flex items-center gap-1.5 px-2.5 py-1 text-xs font-medium text-red-600 dark:text-red-400 bg-red-500/10 hover:bg-red-500/20 rounded-lg transition-colors whitespace-nowrap"
                      >
                        <Square className="w-3 h-3 fill-current" aria-hidden="true" />
                        <span>{t('chat.stop')}</span>
                      </button>
                    </div>

                    {liveThoughts.trim().length > 0 && (
                      <div className="max-w-[68ch] rounded-xl border border-black/[0.07] dark:border-white/[0.08] bg-black/[0.02] dark:bg-white/[0.025] overflow-hidden">
                        <button
                          type="button"
                          onClick={() => setLiveThoughtsOpen((v) => !v)}
                          className="w-full px-3 py-2 flex items-center justify-between gap-2 text-xs text-[#52525B] dark:text-[#9AA0A6] hover:text-[#18181B] dark:hover:text-[#E8EAED] transition-colors"
                        >
                          <span className="inline-flex items-center gap-1.5 font-medium">
                            <Sparkles className="w-3 h-3 text-[#2563EB] dark:text-[#8AB4F8]" aria-hidden="true" />
                            <span>{t('chat.aiThoughtsLive')}</span>
                          </span>
                          <ChevronDown
                            className={`w-3.5 h-3.5 transition-transform ${
                              liveThoughtsOpen ? 'rotate-180' : ''
                            }`}
                            aria-hidden="true"
                          />
                        </button>
                        {liveThoughtsOpen && (
                          <div className="px-3 pb-3 pt-1 border-t border-black/[0.05] dark:border-white/[0.06] text-xs leading-relaxed text-[#52525B] dark:text-[#9AA0A6] whitespace-pre-wrap max-h-48 overflow-y-auto">
                            {liveThoughts}
                          </div>
                        )}
                      </div>
                    )}

                    <div className="space-y-2.5 animate-pulse">
                      <div className="h-4 w-2/3 rounded bg-black/[0.06] dark:bg-white/[0.07]" />
                      <div
                        className={`grid gap-3 pt-1 ${
                          isPhoneFrame ? 'grid-cols-1' : 'grid-cols-1 sm:grid-cols-2'
                        }`}
                      >
                        <div className="h-32 rounded-xl bg-black/[0.04] dark:bg-white/[0.04]" />
                        <div className="h-32 rounded-xl bg-black/[0.04] dark:bg-white/[0.04]" />
                      </div>
                    </div>
                  </div>
                );
              })()}
            </div>
          )}
        </div>
      </div>

      {/* Unified Gemini × Claude floating composer aligned on the exact same 820px axis */}
      <div
        className={`${
          isPhoneFrame
            ? 'px-3 pb-3 pt-1.5'
            : 'px-3 sm:px-6 pb-[max(0.75rem,env(safe-area-inset-bottom))] sm:pb-4 pt-1.5 sm:pt-2'
        } shrink-0`}
      >
        <form
          onSubmit={handleSubmit}
          className="max-w-[820px] mx-auto rounded-2xl bg-white dark:bg-[#1E1F22] border border-black/[0.09] dark:border-white/[0.09] shadow-[0_2px_16px_rgba(0,0,0,0.04)] dark:shadow-[0_4px_24px_rgba(0,0,0,0.28)] focus-within:border-[#2563EB]/50 dark:focus-within:border-[#8AB4F8]/40 transition-colors"
        >
          <input
            ref={fileInputRef}
            type="file"
            accept=".pdf,.txt,.md,.csv,image/png,image/jpeg,image/webp,image/heic,image/heif"
            onChange={handleFileChange}
            className="hidden"
          />

          {(attachmentLabel || fileError) && (
            <div className="px-4 pt-3 flex flex-wrap items-center gap-2">
              {attachmentLabel && (
                <div className="inline-flex items-center gap-2 px-2.5 py-1 text-xs text-[#3F3F46] dark:text-[#D4D7DD] bg-black/[0.05] dark:bg-white/[0.07] rounded-lg max-w-full">
                  <FileText className="w-3.5 h-3.5 shrink-0" aria-hidden="true" />
                  <span className="truncate">{attachmentLabel}</span>
                  <button
                    type="button"
                    onClick={clearAttachment}
                    aria-label={t('chat.removeAttachment')}
                    className="text-[#71717A] hover:text-[#18181B] dark:hover:text-white shrink-0"
                  >
                    <X className="w-3.5 h-3.5" aria-hidden="true" />
                  </button>
                </div>
              )}
              {fileError && (
                <div className="flex flex-wrap items-center gap-2">
                  <span className="text-xs text-red-600 dark:text-red-400">
                    {fileError}
                  </span>
                  {onOpenBilling && maxUploadBytes <= DEFAULT_MAX_UPLOAD_BYTES && (
                    <button
                      type="button"
                      onClick={onOpenBilling}
                      className="text-xs font-semibold text-[#2563EB] dark:text-[#8AB4F8] hover:underline"
                    >
                      {t('chat.upgradeCta')}
                    </button>
                  )}
                </div>
              )}
            </div>
          )}

          {inputLooksLikeCards && (
            <div className="mx-4 mt-2.5 px-3 py-1.5 rounded-lg bg-[#2563EB]/[0.07] dark:bg-[#8AB4F8]/[0.09] border border-[#2563EB]/20 dark:border-[#8AB4F8]/20 flex flex-wrap items-center justify-between gap-2 text-xs">
              <span className="text-[#1E40AF] dark:text-[#BFD6FF]">
                {t('chat.readyCardsHint')}
              </span>
              <button
                type="button"
                onClick={() => onChangeBrainMode('import')}
                className="px-2.5 py-1 rounded-md bg-[#2563EB] text-white font-medium hover:bg-[#1D4ED8] transition-colors shrink-0"
              >
                {t('chat.switchToImport')}
              </button>
            </div>
          )}

          <textarea
            ref={textareaRef}
            value={input}
            onChange={(e) => setInput(e.target.value)}
            onKeyDown={(e) => {
              if (e.key === 'Enter' && !e.shiftKey) {
                e.preventDefault();
                handleSubmit();
              }
            }}
            rows={1}
            placeholder={
              brainMode === 'style'
                ? t('chat.placeholder.style')
                : brainMode === 'deck'
                  ? t('chat.placeholder.deck')
                  : brainMode === 'import'
                    ? t('chat.placeholder.import')
                    : t('chat.placeholder.universal')
            }
            className="w-full bg-transparent px-3.5 sm:px-4 pt-3 pb-1.5 text-[16px] sm:text-[14.5px] min-h-[42px] sm:min-h-[46px] max-h-[140px] overflow-y-auto text-[#18181B] dark:text-[#E8EAED] placeholder:text-[#8A8F98] dark:placeholder:text-[#7B808A] focus:outline-none resize-none leading-relaxed"
          />

          <div className="px-2.5 sm:px-3 pb-2.5 pt-1 flex items-center justify-between gap-1.5">
            <div className="flex items-center gap-1 sm:gap-1.5 min-w-0 flex-1">
              {(brainMode === 'universal' || brainMode === 'import') && (
                <button
                  type="button"
                  onClick={() => fileInputRef.current?.click()}
                  title={t('chat.attachTooltip')}
                  aria-label={t('chat.attachTooltip')}
                  className="h-8 w-8 sm:w-auto sm:px-2.5 inline-flex items-center justify-center gap-1.5 text-xs font-medium text-[#52525B] dark:text-[#9AA0A6] hover:text-[#18181B] dark:hover:text-white hover:bg-black/[0.05] dark:hover:bg-white/[0.06] rounded-lg transition-colors whitespace-nowrap shrink-0"
                >
                  <Paperclip className="w-3.5 h-3.5" aria-hidden="true" />
                  {!isPhoneFrame && <span className="hidden sm:inline">{t('chat.file')}</span>}
                </button>
              )}

              {/* Desktop 4-tab mode switcher */}
              <div
                role="tablist"
                aria-label={t('chat.brainModeAria')}
                className={`${
                  isPhoneFrame ? 'hidden' : 'hidden sm:inline-flex'
                } items-center rounded-lg bg-black/[0.045] dark:bg-white/[0.06] p-0.5 text-[11px] shrink-0`}
              >
                {brainModes.map((m) => (
                  <button
                    key={m.id}
                    type="button"
                    role="tab"
                    aria-selected={brainMode === m.id}
                    onClick={() => onChangeBrainMode(m.id)}
                    className={`px-2.5 py-1 rounded-md transition-colors whitespace-nowrap ${
                      brainMode === m.id
                        ? 'bg-white dark:bg-[#2A2C32] text-[#18181B] dark:text-white font-medium shadow-xs'
                        : 'text-[#71717A] dark:text-[#9AA0A6] hover:text-[#18181B] dark:hover:text-white'
                    }`}
                  >
                    {m.label}
                  </button>
                ))}
              </div>

              {/* Mobile compact mode dropdown pill */}
              <div className={`relative shrink-0 ${isPhoneFrame ? 'block' : 'sm:hidden'}`}>
                <button
                  type="button"
                  aria-haspopup="listbox"
                  aria-expanded={modeMenuOpen}
                  aria-label={t('chat.brainModeAria')}
                  onClick={() => {
                    setModeMenuOpen((v) => !v);
                    setStyleMenuOpen(false);
                    setDeckMenuOpen(false);
                  }}
                  className="h-8 px-2.5 inline-flex items-center gap-1.5 rounded-lg bg-black/[0.05] dark:bg-white/[0.07] hover:bg-black/[0.08] dark:hover:bg-white/[0.1] text-xs font-medium text-[#18181B] dark:text-[#E8EAED] transition-colors max-w-[130px]"
                >
                  <Sparkles className="w-3.5 h-3.5 text-[#2563EB] dark:text-[#8AB4F8] shrink-0" aria-hidden="true" />
                  <span className="truncate">{currentModeLabel}</span>
                  <ChevronDown className="w-3 h-3 opacity-70 shrink-0" aria-hidden="true" />
                </button>

                {modeMenuOpen && (
                  <>
                    <div
                      className="fixed inset-0 z-20"
                      onClick={() => setModeMenuOpen(false)}
                      aria-hidden="true"
                    />
                    <div
                      role="listbox"
                      aria-label={t('chat.brainModeAria')}
                      className="absolute left-0 bottom-full mb-2 w-52 max-w-[calc(100vw-2rem)] z-30 bg-white dark:bg-[#23252A] border border-black/[0.08] dark:border-white/[0.08] rounded-xl shadow-lg py-1.5"
                    >
                      <div className="px-3 py-1.5 text-[11px] font-medium text-[#71717A] dark:text-[#8E929B]">
                        {t('chat.brainModeAria')}
                      </div>
                      {brainModes.map((m) => (
                        <button
                          key={m.id}
                          type="button"
                          role="option"
                          aria-selected={brainMode === m.id}
                          onClick={() => {
                            onChangeBrainMode(m.id);
                            setModeMenuOpen(false);
                          }}
                          className={`w-full text-left px-3 py-2 text-xs flex items-center justify-between gap-2 transition-colors ${
                            brainMode === m.id
                              ? 'bg-black/[0.05] dark:bg-white/[0.08] text-[#18181B] dark:text-white font-medium'
                              : 'text-[#3F3F46] dark:text-[#C4C7CE] hover:bg-black/[0.03] dark:hover:bg-white/[0.04]'
                          }`}
                        >
                          <span className="truncate">{m.label}</span>
                          {brainMode === m.id && (
                            <Check className="w-3.5 h-3.5 text-[#2563EB] dark:text-[#8AB4F8] shrink-0" aria-hidden="true" />
                          )}
                        </button>
                      ))}
                    </div>
                  </>
                )}
              </div>

              {/* Style selector (shown in universal, import and style modes) */}
              {(brainMode === 'universal' || brainMode === 'import' || brainMode === 'style') && (
                <div className="relative min-w-0">
                  <button
                    type="button"
                    onClick={() => {
                      setStyleMenuOpen((v) => !v);
                      setModeMenuOpen(false);
                      setDeckMenuOpen(false);
                    }}
                    className={`h-8 inline-flex items-center gap-1.5 px-2 sm:px-2.5 text-xs font-medium text-[#52525B] dark:text-[#9AA0A6] hover:text-[#18181B] dark:hover:text-white hover:bg-black/[0.05] dark:hover:bg-white/[0.06] rounded-lg transition-colors ${
                      isPhoneFrame ? 'max-w-[136px]' : 'max-w-[136px] sm:max-w-[210px]'
                    }`}
                  >
                    <Palette className="w-3.5 h-3.5 shrink-0" aria-hidden="true" />
                    <span className="truncate">
                      {brainMode === 'style'
                        ? t('chat.stylePrefix', { name: activeTargetStyle?.name ?? t('chat.selectStylePlaceholder') })
                        : (selectedStyle?.name ?? t('chat.autoStyle'))}
                    </span>
                    <ChevronDown className="w-3 h-3 shrink-0 opacity-70" aria-hidden="true" />
                  </button>

                  {styleMenuOpen && (
                    <>
                      <div
                        className="fixed inset-0 z-20"
                        onClick={() => setStyleMenuOpen(false)}
                        aria-hidden="true"
                      />
                      <div className="absolute left-0 bottom-full mb-2 w-64 max-w-[calc(100vw-2rem)] max-h-72 overflow-y-auto z-30 bg-white dark:bg-[#23252A] border border-black/[0.08] dark:border-white/[0.08] rounded-xl shadow-lg py-1.5">
                        <div className="px-3 py-1.5 text-[11px] font-medium text-[#71717A] dark:text-[#8E929B]">
                          {brainMode === 'style' ? t('chat.styleMenuEdit') : t('chat.styleMenuNew')}
                        </div>
                        {brainMode !== 'style' && (
                          <button
                            type="button"
                            onClick={() => {
                              onSelectStyle('');
                              setStyleMenuOpen(false);
                            }}
                            className={`w-full text-left px-3 py-2 text-xs transition-colors ${
                              !selectedStyleId
                                ? 'bg-black/[0.05] dark:bg-white/[0.08] text-[#18181B] dark:text-white font-medium'
                                : 'text-[#3F3F46] dark:text-[#C4C7CE] hover:bg-black/[0.03] dark:hover:bg-white/[0.04]'
                            }`}
                          >
                            {t('chat.autoStyle')}
                          </button>
                        )}
                        {styles.map((style) => {
                          const currentId =
                            brainMode === 'style'
                              ? (activeTargetStyle?.id || '')
                              : selectedStyleId;
                          return (
                            <button
                              key={style.id}
                              type="button"
                              onClick={() => {
                                if (brainMode === 'style') onSelectTargetStyle(style.id);
                                else onSelectStyle(style.id);
                                setStyleMenuOpen(false);
                              }}
                              className={`w-full text-left px-3 py-2 text-xs transition-colors ${
                                style.id === currentId
                                  ? 'bg-black/[0.05] dark:bg-white/[0.08] text-[#18181B] dark:text-white font-medium'
                                  : 'text-[#3F3F46] dark:text-[#C4C7CE] hover:bg-black/[0.03] dark:hover:bg-white/[0.04]'
                              }`}
                            >
                              {style.name}
                            </button>
                          );
                        })}
                      </div>
                    </>
                  )}
                </div>
              )}

              {/* Deck selector (shown in deck mode) */}
              {brainMode === 'deck' && (
                <div className="relative min-w-0">
                  <button
                    type="button"
                    onClick={() => {
                      setDeckMenuOpen((v) => !v);
                      setModeMenuOpen(false);
                      setStyleMenuOpen(false);
                    }}
                    className={`h-8 inline-flex items-center gap-1.5 px-2 sm:px-2.5 text-xs font-medium text-[#52525B] dark:text-[#9AA0A6] hover:text-[#18181B] dark:hover:text-white hover:bg-black/[0.05] dark:hover:bg-white/[0.06] rounded-lg transition-colors ${
                      isPhoneFrame ? 'max-w-[155px]' : 'max-w-[155px] sm:max-w-[240px]'
                    }`}
                  >
                    <Folder className="w-3.5 h-3.5 shrink-0" aria-hidden="true" />
                    <span className="truncate">
                      {activeTargetDeck
                        ? t('chat.deckPrefix', { title: activeTargetDeck.title, count: activeTargetDeck.cardCount })
                        : t('chat.selectDeckPlaceholder')}
                    </span>
                    <ChevronDown className="w-3 h-3 shrink-0 opacity-70" aria-hidden="true" />
                  </button>

                  {deckMenuOpen && (
                    <>
                      <div
                        className="fixed inset-0 z-20"
                        onClick={() => setDeckMenuOpen(false)}
                        aria-hidden="true"
                      />
                      <div className="absolute left-0 bottom-full mb-2 w-72 max-w-[calc(100vw-2rem)] max-h-72 overflow-y-auto z-30 bg-white dark:bg-[#23252A] border border-black/[0.08] dark:border-white/[0.08] rounded-xl shadow-lg py-1.5">
                        <div className="px-3 py-1.5 text-[11px] font-medium text-[#71717A] dark:text-[#8E929B]">
                          {t('chat.deckMenuHeader')}
                        </div>
                        {decks.length === 0 ? (
                          <div className="px-3 py-2 text-xs text-[#71717A]">{t('chat.noSavedDecks')}</div>
                        ) : (
                          decks.map((d) => (
                            <button
                              key={d.id}
                              type="button"
                              onClick={() => {
                                onSelectTargetDeck(d.id);
                                setDeckMenuOpen(false);
                              }}
                              className={`w-full text-left px-3 py-2 text-xs flex items-center justify-between gap-2 transition-colors ${
                                d.id === activeTargetDeck?.id
                                  ? 'bg-black/[0.05] dark:bg-white/[0.08] text-[#18181B] dark:text-white font-medium'
                                  : 'text-[#3F3F46] dark:text-[#C4C7CE] hover:bg-black/[0.03] dark:hover:bg-white/[0.04]'
                              }`}
                            >
                              <span className="truncate">{d.title}</span>
                              <span className="text-[11px] text-[#71717A] tabular-nums shrink-0">
                                {d.cardCount}
                              </span>
                            </button>
                          ))
                        )}
                      </div>
                    </>
                  )}
                </div>
              )}
            </div>

            {isGenerating ? (
              <button
                type="button"
                onClick={onCancelGeneration}
                aria-label={t('chat.stopGeneration')}
                title={t('chat.stopGeneration')}
                className="w-8 h-8 rounded-full flex items-center justify-center bg-red-600 text-white hover:bg-red-700 transition-colors shrink-0"
              >
                <Square className="w-3.5 h-3.5 fill-current" aria-hidden="true" />
              </button>
            ) : (
              <button
                type="submit"
                disabled={!canSend}
                aria-label={t('chat.sendRequest')}
                className="w-8 h-8 rounded-full flex items-center justify-center bg-[#18181B] dark:bg-[#E8EAED] text-white dark:text-[#131314] hover:bg-[#2563EB] dark:hover:bg-white disabled:opacity-30 disabled:cursor-not-allowed transition-colors shrink-0"
              >
                <ArrowUp className="w-4 h-4" aria-hidden="true" />
              </button>
            )}
          </div>
        </form>

        <p className="hidden sm:block max-w-[820px] mx-auto mt-2 text-center text-[11px] text-[#8A8F98] dark:text-[#6E737D]">
          {t('chat.composerHint', {
            limit: t('common.mb', { n: Math.max(1, Math.round((maxUploadBytes || DEFAULT_MAX_UPLOAD_BYTES) / (1024 * 1024))) }),
          })}
        </p>
      </div>
    </div>
  );
}
