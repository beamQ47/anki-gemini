import { useEffect, useMemo, useState } from 'react';
import {
  Check,
  ChevronDown,
  ChevronRight,
  ChevronsDownUp,
  ChevronsUpDown,
  Folder,
  FolderOpen,
  Layers,
  Plus,
  Search,
  X,
} from 'lucide-react';
import type { DeckNode, Flashcard } from './types';
import { useI18n } from '../lib/i18n';

interface SaveDeckModalProps {
  cards: Flashcard[] | null;
  decks: DeckNode[];
  onClose: () => void;
  onSaveToDeck: (deckId: string, cards: Flashcard[]) => void;
  onCreateAndSave: (title: string, parentId: string | null, cards: Flashcard[]) => void;
}

const naturalSort = (a: DeckNode, b: DeckNode) =>
  a.title.localeCompare(b.title, 'uk', { numeric: true, sensitivity: 'base' });

export function SaveDeckModal({
  cards,
  decks,
  onClose,
  onSaveToDeck,
  onCreateAndSave,
}: SaveDeckModalProps) {
  const { t, fc } = useI18n();
  const [search, setSearch] = useState('');
  const [selectedId, setSelectedId] = useState<string>(decks[0]?.id ?? '');
  useEffect(() => {
    if ((!selectedId || !decks.some((d) => d.id === selectedId)) && decks.length > 0) {
      setSelectedId(decks[0].id);
    }
  }, [decks, selectedId]);
  const [newDeckName, setNewDeckName] = useState('');
  const [newDeckParentId, setNewDeckParentId] = useState<string>('');
  const [creatingNew, setCreatingNew] = useState(false);
  const [collapsedIds, setCollapsedIds] = useState<Record<string, boolean>>({});

  const { childrenMap, parentDeckIds, subtreeCardCount } = useMemo(() => {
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
      subtreeCardCount: countCache,
    };
  }, [decks]);

  const query = search.trim().toLowerCase();

  const matchingVisibility = useMemo(() => {
    if (!query) return null;
    const visible = new Set<string>();
    const byId = new Map(decks.map((d) => [d.id, d]));

    for (const deck of decks) {
      if (deck.title.toLowerCase().includes(query)) {
        visible.add(deck.id);
        let cur = deck.parentId ? byId.get(deck.parentId) : undefined;
        while (cur) {
          visible.add(cur.id);
          cur = cur.parentId ? byId.get(cur.parentId) : undefined;
        }
      }
    }
    return visible;
  }, [decks, query]);

  if (!cards) return null;

  const allCollapsed =
    parentDeckIds.length > 0 && parentDeckIds.every((id) => Boolean(collapsedIds[id]));

  const handleToggleAllBranches = () => {
    if (allCollapsed) {
      setCollapsedIds({});
    } else {
      const next: Record<string, boolean> = {};
      for (const id of parentDeckIds) {
        next[id] = true;
      }
      setCollapsedIds(next);
    }
  };

  const toggleBranch = (deckId: string, e: React.MouseEvent) => {
    e.stopPropagation();
    setCollapsedIds((prev) => ({ ...prev, [deckId]: !prev[deckId] }));
  };

  const handleConfirm = () => {
    if (creatingNew && newDeckName.trim()) {
      onCreateAndSave(newDeckName.trim(), newDeckParentId || null, cards);
      onClose();
      return;
    }
    if (selectedId) {
      onSaveToDeck(selectedId, cards);
      onClose();
    }
  };

  const renderTreeNodes = (parentId: string | null, depth: number): React.ReactNode => {
    const siblings = (childrenMap.get(parentId) ?? []).filter(
      (d) => !matchingVisibility || matchingVisibility.has(d.id)
    );

    return siblings.map((deck) => {
      const allKids = childrenMap.get(deck.id) ?? [];
      const hasKids = allKids.length > 0;
      const isCollapsed = query ? false : Boolean(collapsedIds[deck.id]);
      const isSelected = selectedId === deck.id;
      const totalCards = subtreeCardCount.get(deck.id) ?? deck.cardCount;

      return (
        <div key={deck.id}>
          <div
            role="button"
            tabIndex={0}
            onClick={() => setSelectedId(deck.id)}
            onKeyDown={(e) => {
              if (e.key === 'Enter' || e.key === ' ') {
                e.preventDefault();
                setSelectedId(deck.id);
              }
            }}
            style={{ paddingLeft: `${10 + depth * 20}px` }}
            className={`w-full pr-3 py-2 rounded-xl flex items-center justify-between gap-2 text-left transition-colors select-none ${
              isSelected
                ? 'bg-[#2563EB]/10 dark:bg-[#8AB4F8]/14 text-[#18181B] dark:text-white'
                : 'hover:bg-black/[0.04] dark:hover:bg-white/[0.05] text-[#3F3F46] dark:text-[#C4C7CE]'
            }`}
          >
            <div className="flex items-center gap-1.5 min-w-0 flex-1">
              {hasKids ? (
                <button
                  type="button"
                  onClick={(e) => toggleBranch(deck.id, e)}
                  aria-label={isCollapsed ? t('sidebar.expandBranch') : t('sidebar.collapseBranch')}
                  className="p-1 -ml-1 text-[#71717A] dark:text-[#8E929B] hover:text-[#18181B] dark:hover:text-white hover:bg-black/[0.06] dark:hover:bg-white/[0.08] rounded-md transition-colors shrink-0"
                >
                  {isCollapsed ? (
                    <ChevronRight className="w-3.5 h-3.5" aria-hidden="true" />
                  ) : (
                    <ChevronDown className="w-3.5 h-3.5" aria-hidden="true" />
                  )}
                </button>
              ) : (
                <span className="w-5 shrink-0" aria-hidden="true" />
              )}

              {hasKids ? (
                isCollapsed ? (
                  <Folder className="w-4 h-4 text-[#71717A] dark:text-[#8E929B] shrink-0" aria-hidden="true" />
                ) : (
                  <FolderOpen className="w-4 h-4 text-[#71717A] dark:text-[#8E929B] shrink-0" aria-hidden="true" />
                )
              ) : (
                <Layers className="w-3.5 h-3.5 text-[#A1A1AA] dark:text-[#6E737D] shrink-0" aria-hidden="true" />
              )}

              <span className="text-sm font-medium truncate">{deck.title}</span>

              {hasKids && isCollapsed && (
                <span className="text-[11px] text-[#71717A] dark:text-[#7B808A] tabular-nums shrink-0">
                  · +{allKids.length}
                </span>
              )}
            </div>

            <div className="flex items-center gap-2.5 shrink-0">
              <span className="font-mono text-xs text-[#71717A] dark:text-[#8E929B] tabular-nums">
                {totalCards}
              </span>
              {isSelected && (
                <Check
                  className="w-4 h-4 text-[#2563EB] dark:text-[#8AB4F8]"
                  aria-hidden="true"
                />
              )}
            </div>
          </div>

          {hasKids && !isCollapsed && (
            <div className="relative">
              <span
                aria-hidden="true"
                style={{ left: `${19 + depth * 20}px` }}
                className="absolute top-0 bottom-1.5 w-px bg-black/[0.07] dark:bg-white/[0.07]"
              />
              {renderTreeNodes(deck.id, depth + 1)}
            </div>
          )}
        </div>
      );
    });
  };

  const hasVisibleResults =
    !matchingVisibility || matchingVisibility.size > 0;

  return (
    <div
      className="fixed inset-0 z-50 flex items-center justify-center p-4 bg-black/55 backdrop-blur-xs"
      onClick={onClose}
    >
      <div
        onClick={(e) => e.stopPropagation()}
        className="w-full max-w-xl bg-[#F9F9F7] dark:bg-[#191A1D] border border-black/[0.08] dark:border-white/[0.08] rounded-2xl shadow-2xl overflow-hidden flex flex-col max-h-[86dvh]"
      >
        <div className="px-6 py-4 border-b border-black/[0.07] dark:border-white/[0.07] flex items-center justify-between gap-4">
          <div>
            <h2 className="text-base font-semibold text-[#18181B] dark:text-[#F1F3F4]">
              {t('saveDeck.title')}
            </h2>
            <p className="text-xs text-[#71717A] dark:text-[#8E929B] tabular-nums">
              {t('saveDeck.subtitle', { cards: fc(cards.length, 'cards') })}
            </p>
          </div>

          <button
            type="button"
            onClick={onClose}
            aria-label={t('common.close')}
            className="p-1.5 text-[#71717A] hover:text-[#18181B] dark:hover:text-white rounded-lg hover:bg-black/[0.05] dark:hover:bg-white/[0.07]"
          >
            <X className="w-4 h-4" aria-hidden="true" />
          </button>
        </div>

        <div className="p-5 space-y-3.5 overflow-y-auto overscroll-contain">
          <div className="flex flex-wrap items-center gap-2">
            <div className="relative flex-1 min-w-[200px]">
              <Search
                className="w-4 h-4 text-[#71717A] absolute left-3 top-1/2 -translate-y-1/2 pointer-events-none"
                aria-hidden="true"
              />
              <input
                type="text"
                value={search}
                onChange={(e) => setSearch(e.target.value)}
                placeholder={t('saveDeck.searchPlaceholder')}
                className="w-full pl-9 pr-3 py-2 text-xs bg-white dark:bg-[#202126] border border-black/[0.08] dark:border-white/[0.08] rounded-xl text-[#18181B] dark:text-[#E8EAED] focus:outline-none focus:border-[#2563EB]"
              />
            </div>

            {!creatingNew && parentDeckIds.length > 0 && (
              <button
                type="button"
                onClick={handleToggleAllBranches}
                title={allCollapsed ? t('sidebar.expandAll') : t('sidebar.collapseAll')}
                className="inline-flex items-center gap-1.5 px-3 py-2 text-xs font-medium text-[#3F3F46] dark:text-[#D4D7DD] bg-white dark:bg-[#202126] hover:bg-black/[0.03] dark:hover:bg-white/[0.06] border border-black/[0.08] dark:border-white/[0.08] rounded-xl transition-colors whitespace-nowrap shrink-0"
              >
                {allCollapsed ? (
                  <>
                    <ChevronsUpDown className="w-3.5 h-3.5" aria-hidden="true" />
                    <span>{t('saveDeck.expandAll')}</span>
                  </>
                ) : (
                  <>
                    <ChevronsDownUp className="w-3.5 h-3.5" aria-hidden="true" />
                    <span>{t('saveDeck.collapseAll')}</span>
                  </>
                )}
              </button>
            )}

            <button
              type="button"
              onClick={() => setCreatingNew((v) => !v)}
              className={`inline-flex items-center gap-1.5 px-3 py-2 text-xs font-medium rounded-xl border transition-colors whitespace-nowrap shrink-0 ${
                creatingNew
                  ? 'bg-[#2563EB] text-white border-[#2563EB]'
                  : 'bg-white dark:bg-[#202126] text-[#3F3F46] dark:text-[#D4D7DD] border-black/[0.08] dark:border-white/[0.08]'
              }`}
            >
              <Plus className="w-3.5 h-3.5" aria-hidden="true" />
              <span>{t('saveDeck.newButton')}</span>
            </button>
          </div>

          {creatingNew ? (
            <div className="p-4 rounded-xl bg-white dark:bg-[#202126] border border-black/[0.08] dark:border-white/[0.08] space-y-3">
              <div className="space-y-1.5">
                <label className="text-xs font-medium text-[#52525B] dark:text-[#9AA0A6]">
                  {t('saveDeck.newDeckNameLabel')}
                </label>
                <input
                  type="text"
                  autoFocus
                  value={newDeckName}
                  onChange={(e) => setNewDeckName(e.target.value)}
                  placeholder={t('saveDeck.newDeckNamePlaceholder')}
                  className="w-full px-3 py-2 text-sm bg-transparent border border-black/[0.1] dark:border-white/[0.1] rounded-lg text-[#18181B] dark:text-[#F1F3F4] focus:outline-none focus:border-[#2563EB]"
                />
              </div>

              <div className="space-y-1.5">
                <label className="text-xs font-medium text-[#52525B] dark:text-[#9AA0A6]">
                  {t('saveDeck.parentLabel')}
                </label>
                <select
                  value={newDeckParentId}
                  onChange={(e) => setNewDeckParentId(e.target.value)}
                  className="w-full px-3 py-2 text-xs bg-[#F9F9F7] dark:bg-[#191A1D] border border-black/[0.1] dark:border-white/[0.1] rounded-lg text-[#18181B] dark:text-[#F1F3F4] focus:outline-none focus:border-[#2563EB]"
                >
                  <option value="">{t('saveDeck.rootOption')}</option>
                  {decks.map((d) => (
                    <option key={d.id} value={d.id}>
                      {d.title}
                    </option>
                  ))}
                </select>
              </div>
            </div>
          ) : (
            <div className="space-y-0.5 max-h-[340px] overflow-y-auto pr-1">
              {hasVisibleResults ? (
                renderTreeNodes(null, 0)
              ) : (
                <div className="py-10 text-center text-xs text-[#71717A] dark:text-[#8E929B]">
                  {t('sidebar.deckNotFound', { query: search })}
                </div>
              )}
            </div>
          )}
        </div>

        <div className="px-6 py-4 border-t border-black/[0.07] dark:border-white/[0.07] flex items-center justify-end gap-2">
          <button
            type="button"
            onClick={onClose}
            className="px-4 py-2 text-xs font-medium text-[#52525B] dark:text-[#9AA0A6] hover:text-[#18181B] dark:hover:text-white rounded-xl transition-colors"
          >
            {t('common.cancel')}
          </button>
          <button
            type="button"
            onClick={handleConfirm}
            disabled={creatingNew ? !newDeckName.trim() : !selectedId}
            className="px-5 py-2 text-xs font-semibold text-white bg-[#18181B] dark:bg-[#E8EAED] dark:text-[#131314] hover:bg-[#2563EB] dark:hover:bg-white disabled:opacity-40 rounded-xl transition-colors"
          >
            {t('saveDeck.saveButton', { cards: fc(cards.length, 'cards') })}
          </button>
        </div>
      </div>
    </div>
  );
}
