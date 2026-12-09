import { useMemo, useState } from 'react';
import {
  ChevronDown,
  ChevronRight,
  ChevronsDownUp,
  ChevronsUpDown,
  Download,
  Folder,
  FolderOpen,
  Layers,
  MessageSquare,
  PanelLeftClose,
  Pencil,
  Plus,
  Search,
  Settings,
  Trash2,
} from 'lucide-react';
import type { ChatSession, DeckNode } from './types';
import { localizeStoredChatTitle, localizeStoredTimestamp, useI18n } from '../lib/i18n';

type SidebarTab = 'decks' | 'chats';

interface SidebarProps {
  isOpen: boolean;
  onClose: () => void;
  decks: DeckNode[];
  selectedDeckId: string | null;
  onSelectDeck: (deck: DeckNode) => void;
  chats: ChatSession[];
  activeChatId: string;
  onSelectChat: (chatId: string) => void;
  onRequestDeleteChat: (chat: ChatSession) => void;
  onNewChat: () => void;
  onCreateDeck: (parentId: string | null) => void;
  onRequestDeleteDeck: (deck: DeckNode) => void;
  onExportDeck: (deck: DeckNode) => void;
  onOpenAccountSettings: () => void;
  userEmail?: string;
  isPhoneFrame?: boolean;
}

const naturalSort = (a: DeckNode, b: DeckNode) =>
  a.title.localeCompare(b.title, 'uk', { numeric: true, sensitivity: 'base' });

export function Sidebar({
  isOpen,
  onClose,
  decks,
  selectedDeckId,
  onSelectDeck,
  chats,
  activeChatId,
  onSelectChat,
  onRequestDeleteChat,
  onNewChat,
  onCreateDeck,
  onRequestDeleteDeck,
  onExportDeck,
  onOpenAccountSettings,
  userEmail = 'zadarko12@gmail.com',
  isPhoneFrame = false,
}: SidebarProps) {
  const { lang, t, fc } = useI18n();
  const [activeTab, setActiveTab] = useState<SidebarTab>('decks');
  const [search, setSearch] = useState('');
  const [expandedIds, setExpandedIds] = useState<Record<string, boolean>>({
    'deck-npzib': true,
    'deck-physics': true,
  });

  const totalCards = useMemo(
    () => decks.reduce((sum, d) => sum + d.cardCount, 0),
    [decks]
  );

  const { childrenMap, parentDeckIds, subtreeCountMap } = useMemo(() => {
    const map = new Map<string | null, DeckNode[]>();
    for (const deck of decks) {
      const list = map.get(deck.parentId) ?? [];
      list.push(deck);
      map.set(deck.parentId, list);
    }
    for (const [, list] of map) {
      list.sort(naturalSort);
    }

    const parents: string[] = [];
    for (const [parentId, list] of map) {
      if (parentId !== null && list.length > 0) {
        parents.push(parentId);
      }
    }

    const byId = new Map(decks.map((d) => [d.id, d]));
    const countCache = new Map<string, number>();
    const calcCount = (id: string): number => {
      if (countCache.has(id)) return countCache.get(id)!;
      const self = byId.get(id)?.cardCount ?? 0;
      const kids = map.get(id) ?? [];
      const total = self + kids.reduce((acc, k) => acc + calcCount(k.id), 0);
      countCache.set(id, total);
      return total;
    };
    for (const deck of decks) calcCount(deck.id);

    return {
      childrenMap: map,
      parentDeckIds: parents,
      subtreeCountMap: countCache,
    };
  }, [decks]);

  const anyExpanded = parentDeckIds.some((id) => Boolean(expandedIds[id]));

  const toggleAllBranches = () => {
    if (anyExpanded) {
      setExpandedIds({});
    } else {
      const next: Record<string, boolean> = {};
      for (const id of parentDeckIds) {
        next[id] = true;
      }
      setExpandedIds(next);
    }
  };

  const toggleExpand = (id: string, e: React.MouseEvent) => {
    e.stopPropagation();
    setExpandedIds((prev) => ({ ...prev, [id]: !prev[id] }));
  };

  const query = search.trim().toLowerCase();

  const filteredFlatDecks = useMemo(() => {
    if (!query) return null;
    return decks
      .filter((d) => d.title.toLowerCase().includes(query))
      .sort(naturalSort);
  }, [decks, query]);

  const filteredChats = useMemo(() => {
    if (!query) return chats;
    return chats.filter(
      (c) =>
        c.title.toLowerCase().includes(query) ||
        c.messages.some((m) => m.text.toLowerCase().includes(query))
    );
  }, [chats, query]);

  const countChatCards = (chat: ChatSession): number =>
    chat.messages.reduce((sum, m) => sum + (m.cards?.length ?? 0), 0);

  const initials = userEmail.slice(0, 2).toUpperCase() || 'AG';

  const renderDeckRow = (deck: DeckNode, depth: number) => {
    const kids = childrenMap.get(deck.id) ?? [];
    const hasKids = kids.length > 0;
    const isExpanded = Boolean(expandedIds[deck.id]);
    const isSelected = selectedDeckId === deck.id;
    const count = hasKids ? (subtreeCountMap.get(deck.id) ?? deck.cardCount) : deck.cardCount;

    return (
      <div key={deck.id}>
        <div
          role="button"
          tabIndex={0}
          onClick={() => onSelectDeck(deck)}
          onKeyDown={(e) => {
            if (e.key === 'Enter' || e.key === ' ') {
              e.preventDefault();
              onSelectDeck(deck);
            }
          }}
          style={{ paddingLeft: `${10 + depth * 16}px` }}
          className={`group flex items-center justify-between gap-2 pr-2 py-1.5 rounded-lg text-[13.5px] transition-colors duration-150 select-none ${
            isSelected
              ? 'bg-black/[0.06] dark:bg-white/[0.09] text-[#18181B] dark:text-white font-medium'
              : 'text-[#3F3F46] dark:text-[#C4C7CE] hover:bg-black/[0.04] dark:hover:bg-white/[0.05] hover:text-[#18181B] dark:hover:text-white'
          }`}
        >
          <div className="flex items-center gap-1.5 min-w-0 flex-1">
            {hasKids && !filteredFlatDecks ? (
              <button
                type="button"
                aria-label={isExpanded ? t('sidebar.collapseBranch') : t('sidebar.expandBranch')}
                onClick={(e) => toggleExpand(deck.id, e)}
                className="p-0.5 text-[#71717A] dark:text-[#8E929B] hover:text-[#18181B] dark:hover:text-white rounded shrink-0"
              >
                {isExpanded ? (
                  <ChevronDown className="w-3.5 h-3.5" aria-hidden="true" />
                ) : (
                  <ChevronRight className="w-3.5 h-3.5" aria-hidden="true" />
                )}
              </button>
            ) : (
              <span className="w-4.5 shrink-0 flex items-center justify-center text-[#A1A1AA] dark:text-[#5E636E]">
                {hasKids ? (
                  isExpanded ? (
                    <FolderOpen className="w-3.5 h-3.5" aria-hidden="true" />
                  ) : (
                    <Folder className="w-3.5 h-3.5" aria-hidden="true" />
                  )
                ) : (
                  <Layers className="w-3.5 h-3.5 opacity-60" aria-hidden="true" />
                )}
              </span>
            )}
            <span className="truncate">{deck.title}</span>
            {hasKids && !isExpanded && !filteredFlatDecks && (
              <span className="text-[10.5px] text-[#71717A] dark:text-[#7B808A] tabular-nums shrink-0 group-hover:hidden">
                +{kids.length}
              </span>
            )}
          </div>

          <div className="flex items-center gap-1 shrink-0">
            <div
              className={`${
                isSelected ? 'flex' : 'hidden'
              } sm:hidden sm:group-hover:flex items-center gap-0.5`}
            >
              <button
                type="button"
                title={t('sidebar.addSubdeck')}
                aria-label={t('sidebar.addSubdeck')}
                onClick={(e) => {
                  e.stopPropagation();
                  setExpandedIds((prev) => ({ ...prev, [deck.id]: true }));
                  onCreateDeck(deck.id);
                }}
                className="p-1 text-[#71717A] dark:text-[#9AA0A6] hover:text-[#18181B] dark:hover:text-white hover:bg-black/[0.06] dark:hover:bg-white/[0.08] rounded"
              >
                <Plus className="w-3.5 h-3.5" aria-hidden="true" />
              </button>
              <button
                type="button"
                title={t('sidebar.exportApkg')}
                aria-label={t('sidebar.exportApkg')}
                onClick={(e) => {
                  e.stopPropagation();
                  onExportDeck(deck);
                }}
                className="p-1 text-[#71717A] dark:text-[#9AA0A6] hover:text-[#18181B] dark:hover:text-white hover:bg-black/[0.06] dark:hover:bg-white/[0.08] rounded"
              >
                <Download className="w-3.5 h-3.5" aria-hidden="true" />
              </button>
              <button
                type="button"
                title={t('sidebar.editDeck')}
                aria-label={t('sidebar.editDeck')}
                onClick={(e) => {
                  e.stopPropagation();
                  onSelectDeck(deck);
                }}
                className="p-1 text-[#71717A] dark:text-[#9AA0A6] hover:text-[#18181B] dark:hover:text-white hover:bg-black/[0.06] dark:hover:bg-white/[0.08] rounded"
              >
                <Pencil className="w-3 h-3" aria-hidden="true" />
              </button>
              <button
                type="button"
                title={t('sidebar.deleteDeck')}
                aria-label={t('sidebar.deleteDeck')}
                onClick={(e) => {
                  e.stopPropagation();
                  onRequestDeleteDeck(deck);
                }}
                className="p-1 text-[#71717A] dark:text-[#9AA0A6] hover:text-red-500 hover:bg-red-500/10 rounded"
              >
                <Trash2 className="w-3 h-3" aria-hidden="true" />
              </button>
            </div>

            <span
              className={`${
                isSelected ? 'hidden sm:inline sm:group-hover:hidden' : 'group-hover:hidden'
              } font-mono text-[11px] text-[#71717A] dark:text-[#7B808A] tabular-nums pr-1`}
            >
              {count}
            </span>
          </div>
        </div>

        {hasKids && isExpanded && !filteredFlatDecks && (
          <div className="relative">
            <span
              aria-hidden="true"
              style={{ left: `${17 + depth * 16}px` }}
              className="absolute top-0 bottom-1 w-px bg-black/[0.07] dark:bg-white/[0.06]"
            />
            {kids.map((child) => renderDeckRow(child, depth + 1))}
          </div>
        )}
      </div>
    );
  };

  if (!isOpen) return null;

  const rootDecks = childrenMap.get(null) ?? [];

  return (
    <>
      {/* Mobile backdrop */}
      <div
        onClick={onClose}
        className={`${
          isPhoneFrame ? 'absolute' : 'fixed lg:hidden'
        } inset-0 z-30 bg-black/50 backdrop-blur-[2px]`}
        aria-hidden="true"
      />

      <aside
        className={`${
          isPhoneFrame
            ? 'absolute inset-y-0 left-0 z-40 h-full w-[280px] shadow-2xl'
            : 'fixed lg:static inset-y-0 left-0 z-40 w-[276px] max-w-[85vw] h-[100dvh] lg:h-full'
        } shrink-0 flex flex-col bg-[#F2F2EE] dark:bg-[#191A1C] border-r border-black/[0.07] dark:border-white/[0.06]`}
      >
        {/* Top brand row */}
        <div className="h-14 px-4 flex items-center justify-between gap-2 shrink-0">
          <span className="text-[15px] font-semibold tracking-tight text-[#18181B] dark:text-[#F1F3F4] whitespace-nowrap">
            Anki AI Workspace
          </span>
          <button
            type="button"
            onClick={onClose}
            aria-label={t('sidebar.collapse')}
            className="p-1.5 text-[#71717A] dark:text-[#9AA0A6] hover:text-[#18181B] dark:hover:text-white hover:bg-black/[0.05] dark:hover:bg-white/[0.06] rounded-lg transition-colors"
          >
            <PanelLeftClose className="w-4 h-4" aria-hidden="true" />
          </button>
        </div>

        {/* New chat primary action */}
        <div className="px-3 pb-3 shrink-0">
          <button
            type="button"
            onClick={() => {
              onNewChat();
              setActiveTab('chats');
            }}
            className="w-full flex items-center gap-2.5 px-3 py-2 text-sm font-medium text-[#18181B] dark:text-[#E8EAED] bg-white dark:bg-[#232428] hover:bg-black/[0.03] dark:hover:bg-[#2B2D32] border border-black/[0.08] dark:border-white/[0.07] rounded-xl transition-colors whitespace-nowrap"
          >
            <Plus className="w-4 h-4 text-[#2563EB] dark:text-[#8AB4F8] shrink-0" aria-hidden="true" />
            <span>{t('sidebar.newChat')}</span>
          </button>
        </div>

        {/* Segmented switcher: Decks vs Chat History */}
        <div className="px-3 pb-2.5 shrink-0">
          <div className="grid grid-cols-2 gap-1 p-1 rounded-xl bg-black/[0.05] dark:bg-white/[0.05]">
            <button
              type="button"
              onClick={() => {
                setActiveTab('decks');
                setSearch('');
              }}
              className={`inline-flex items-center justify-center gap-1.5 py-1.5 px-2 text-xs font-medium rounded-lg transition-colors whitespace-nowrap ${
                activeTab === 'decks'
                  ? 'bg-white dark:bg-[#27292E] text-[#18181B] dark:text-white shadow-xs'
                  : 'text-[#52525B] dark:text-[#9AA0A6] hover:text-[#18181B] dark:hover:text-white'
              }`}
            >
              <Layers className="w-3.5 h-3.5 shrink-0" aria-hidden="true" />
              <span>{t('sidebar.tab.decks')}</span>
              <span className="font-mono text-[11px] opacity-65 tabular-nums">
                {decks.length}
              </span>
            </button>

            <button
              type="button"
              onClick={() => {
                setActiveTab('chats');
                setSearch('');
              }}
              className={`inline-flex items-center justify-center gap-1.5 py-1.5 px-2 text-xs font-medium rounded-lg transition-colors whitespace-nowrap ${
                activeTab === 'chats'
                  ? 'bg-white dark:bg-[#27292E] text-[#18181B] dark:text-white shadow-xs'
                  : 'text-[#52525B] dark:text-[#9AA0A6] hover:text-[#18181B] dark:hover:text-white'
              }`}
            >
              <MessageSquare className="w-3.5 h-3.5 shrink-0" aria-hidden="true" />
              <span>{t('sidebar.tab.chats')}</span>
              <span className="font-mono text-[11px] opacity-65 tabular-nums">
                {chats.length}
              </span>
            </button>
          </div>
        </div>

        {/* Contextual header + search */}
        <div className="px-3 pb-2 space-y-2 shrink-0">
          <div className="px-1 flex items-center justify-between gap-2">
            {activeTab === 'decks' ? (
              <>
                <span className="text-xs text-[#71717A] dark:text-[#8E929B] tabular-nums">
                  {t('sidebar.totalCards', { count: fc(totalCards, 'cards') })}
                </span>
                <div className="flex items-center gap-0.5">
                  {parentDeckIds.length > 0 && (
                    <button
                      type="button"
                      onClick={toggleAllBranches}
                      title={anyExpanded ? t('sidebar.collapseAll') : t('sidebar.expandAll')}
                      aria-label={anyExpanded ? t('sidebar.collapseAll') : t('sidebar.expandAll')}
                      className="p-1 text-[#71717A] dark:text-[#9AA0A6] hover:text-[#18181B] dark:hover:text-white hover:bg-black/[0.05] dark:hover:bg-white/[0.06] rounded-md transition-colors"
                    >
                      {anyExpanded ? (
                        <ChevronsDownUp className="w-3.5 h-3.5" aria-hidden="true" />
                      ) : (
                        <ChevronsUpDown className="w-3.5 h-3.5" aria-hidden="true" />
                      )}
                    </button>
                  )}
                  <button
                    type="button"
                    onClick={() => onCreateDeck(null)}
                    title={t('sidebar.newDeckTitle')}
                    className="inline-flex items-center gap-1 px-1.5 py-0.5 text-[11px] font-medium text-[#52525B] dark:text-[#9AA0A6] hover:text-[#18181B] dark:hover:text-white hover:bg-black/[0.05] dark:hover:bg-white/[0.06] rounded-md transition-colors whitespace-nowrap"
                  >
                    <Plus className="w-3 h-3" aria-hidden="true" />
                    <span>{t('sidebar.newDeckShort')}</span>
                  </button>
                </div>
              </>
            ) : (
              <span className="text-xs text-[#71717A] dark:text-[#8E929B] tabular-nums">
                {t('sidebar.chatHistoryCount', { count: chats.length })}
              </span>
            )}
          </div>

          <div className="relative">
            <Search
              className="w-3.5 h-3.5 text-[#71717A] dark:text-[#7B808A] absolute left-2.5 top-1/2 -translate-y-1/2 pointer-events-none"
              aria-hidden="true"
            />
            <input
              type="text"
              value={search}
              onChange={(e) => setSearch(e.target.value)}
              placeholder={
                activeTab === 'decks' ? t('sidebar.searchDecks') : t('sidebar.searchChats')
              }
              className="w-full pl-8 pr-2.5 py-1.5 text-[16px] sm:text-xs bg-black/[0.04] dark:bg-white/[0.04] text-[#18181B] dark:text-[#E8EAED] placeholder:text-[#71717A] dark:placeholder:text-[#7B808A] rounded-lg border border-transparent focus:border-[#2563EB]/40 dark:focus:border-[#8AB4F8]/40 focus:bg-white dark:focus:bg-[#202124] focus:outline-none transition-colors"
            />
          </div>
        </div>

        {/* Scrollable content area */}
        {activeTab === 'decks' ? (
          <nav
            aria-label={t('sidebar.deckTreeAria')}
            className="flex-1 min-h-0 overflow-y-auto overscroll-contain px-2 pb-4 space-y-0.5"
          >
            {filteredFlatDecks ? (
              filteredFlatDecks.length > 0 ? (
                filteredFlatDecks.map((d) => renderDeckRow(d, 0))
              ) : (
                <p className="px-3 py-6 text-xs text-center text-[#71717A] dark:text-[#7B808A]">
                  {t('sidebar.deckNotFound', { query: search })}
                </p>
              )
            ) : rootDecks.length > 0 ? (
              rootDecks.map((deck) => renderDeckRow(deck, 0))
            ) : (
              <div className="px-3 py-8 text-center space-y-2.5">
                <p className="text-xs text-[#71717A] dark:text-[#7B808A]">
                  {t('sidebar.noDecks')}
                </p>
                <button
                  type="button"
                  onClick={() => onCreateDeck(null)}
                  className="inline-flex items-center gap-1.5 px-3 py-1.5 text-xs font-medium text-[#18181B] dark:text-[#E8EAED] bg-white dark:bg-[#232428] border border-black/[0.08] dark:border-white/[0.08] rounded-lg"
                >
                  <Plus className="w-3.5 h-3.5" aria-hidden="true" />
                  <span>{t('sidebar.createDeck')}</span>
                </button>
              </div>
            )}
          </nav>
        ) : (
          <nav
            aria-label={t('sidebar.chatHistoryAria')}
            className="flex-1 min-h-0 overflow-y-auto overscroll-contain px-2 pb-4 space-y-1"
          >
            {filteredChats.length === 0 ? (
              <p className="px-3 py-6 text-xs text-center text-[#71717A] dark:text-[#7B808A]">
                {t('sidebar.chatNotFound', { query: search })}
              </p>
            ) : (
              filteredChats.map((chat) => {
                const isActive = chat.id === activeChatId;
                const generatedCount = countChatCards(chat);
                return (
                  <div
                    key={chat.id}
                    role="button"
                    tabIndex={0}
                    onClick={() => onSelectChat(chat.id)}
                    onKeyDown={(e) => {
                      if (e.key === 'Enter' || e.key === ' ') {
                        e.preventDefault();
                        onSelectChat(chat.id);
                      }
                    }}
                    className={`group px-2.5 py-2 rounded-lg flex items-start justify-between gap-2 transition-colors select-none ${
                      isActive
                        ? 'bg-black/[0.06] dark:bg-white/[0.09] text-[#18181B] dark:text-white'
                        : 'text-[#3F3F46] dark:text-[#C4C7CE] hover:bg-black/[0.04] dark:hover:bg-white/[0.05] hover:text-[#18181B] dark:hover:text-white'
                    }`}
                  >
                    <div className="min-w-0 flex-1 space-y-0.5">
                      <div className="text-[13px] font-medium truncate leading-snug">
                        {localizeStoredChatTitle(chat.title, lang)}
                      </div>
                      <div className="flex items-center gap-1.5 text-[11px] text-[#71717A] dark:text-[#7B808A]">
                        <span className="tabular-nums">{localizeStoredTimestamp(chat.updatedAt, lang)}</span>
                        {generatedCount > 0 && (
                          <>
                            <span aria-hidden="true">·</span>
                            <span className="tabular-nums">{fc(generatedCount, 'cards')}</span>
                          </>
                        )}
                      </div>
                    </div>

                    {chats.length > 1 && (
                      <button
                        type="button"
                        title={t('sidebar.deleteChat')}
                        aria-label={t('sidebar.deleteChat')}
                        onClick={(e) => {
                          e.stopPropagation();
                          onRequestDeleteChat(chat);
                        }}
                        className="opacity-75 sm:opacity-0 sm:group-hover:opacity-100 p-1 text-[#71717A] hover:text-red-500 rounded transition-opacity shrink-0"
                      >
                        <Trash2 className="w-3.5 h-3.5" aria-hidden="true" />
                      </button>
                    )}
                  </div>
                );
              })
            )}
          </nav>
        )}

        {/* Single quiet user footer opening Account Settings */}
        <div className="p-2.5 pb-[max(0.625rem,env(safe-area-inset-bottom))] sm:pb-2.5 border-t border-black/[0.07] dark:border-white/[0.06] shrink-0">
          <button
            type="button"
            onClick={onOpenAccountSettings}
            className="w-full p-2 rounded-xl flex items-center justify-between gap-2.5 text-left hover:bg-black/[0.05] dark:hover:bg-white/[0.06] transition-colors group"
          >
            <div className="flex items-center gap-2.5 min-w-0">
              <div className="w-7 h-7 rounded-full bg-[#2563EB]/15 dark:bg-[#8AB4F8]/15 text-[#2563EB] dark:text-[#8AB4F8] text-xs font-semibold flex items-center justify-center shrink-0">
                {initials}
              </div>
              <div className="min-w-0">
                <div className="text-xs font-medium text-[#18181B] dark:text-[#E8EAED] truncate">
                  {userEmail}
                </div>
                <div className="text-[11px] text-[#71717A] dark:text-[#7B808A]">
                  {t('sidebar.accountSettings')}
                </div>
              </div>
            </div>

            <Settings
              className="w-4 h-4 text-[#71717A] dark:text-[#8E929B] group-hover:text-[#18181B] dark:group-hover:text-white transition-colors shrink-0"
              aria-hidden="true"
            />
          </button>
        </div>
      </aside>
    </>
  );
}
