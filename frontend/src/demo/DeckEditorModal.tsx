import { useEffect, useMemo, useRef, useState } from 'react';
import { Download, Eye, ImagePlus, Moon, Plus, Search, Sparkles, Sun, Trash2, X } from 'lucide-react';
import { buildPreviewRender, describeStyleCss, resolveFieldNames } from '../lib/anki';
import { localizeStoredTimestamp, useI18n } from '../lib/i18n';
import { AnkiCardFrame } from './AnkiCardFrame';
import type { CardStyle, CardTemplate, DeckNode, Flashcard } from './types';

interface DeckEditorModalProps {
  isDark?: boolean;
  deck: DeckNode | null;
  allDecks: DeckNode[];
  styles: CardStyle[];
  onClose: () => void;
  onUpdateDeck: (updated: DeckNode) => void;
  onRequestDeleteDeck: (deck: DeckNode) => void;
  onExportDeck: (deck: DeckNode, includeSubtree: boolean) => void;
  onPreviewCards: (
    cards: Flashcard[],
    index?: number,
    modelCss?: string,
    fieldNames?: string[],
    templates?: CardTemplate[],
    frontHtml?: string,
    backHtml?: string
  ) => void;
  onEditWithAi?: (deck: DeckNode) => void;
  onUploadStyleBackground?: (styleId: string, file: File) => Promise<CardStyle | null>;
  onRemoveStyleBackground?: (styleId: string) => Promise<CardStyle | null>;
}

type TabId = 'cards' | 'style' | 'settings';

export function DeckEditorModal({
  isDark = false,
  deck,
  allDecks,
  styles,
  onClose,
  onUpdateDeck,
  onRequestDeleteDeck,
  onExportDeck,
  onPreviewCards,
  onEditWithAi,
  onUploadStyleBackground,
  onRemoveStyleBackground,
}: DeckEditorModalProps) {
  const { lang, t, fc } = useI18n();
  const [tab, setTab] = useState<TabId>('cards');
  const [search, setSearch] = useState('');
  const [titleDraft, setTitleDraft] = useState(deck?.title ?? '');
  const [parentDraft, setParentDraft] = useState<string>(deck?.parentId ?? '');
  const [includeSubtreeExport, setIncludeSubtreeExport] = useState(true);
  const [customCssDraft, setCustomCssDraft] = useState<string | null>(null);
  const [ankiNightMode, setAnkiNightMode] = useState<boolean>(isDark);
  const [bgBusy, setBgBusy] = useState(false);
  const bgInputRef = useRef<HTMLInputElement | null>(null);

  useEffect(() => {
    setAnkiNightMode(isDark);
  }, [isDark]);

  const validParents = useMemo(() => {
    if (!deck) return [];
    const descendants = new Set<string>([deck.id]);
    let changed = true;
    while (changed) {
      changed = false;
      for (const d of allDecks) {
        if (d.parentId && descendants.has(d.parentId) && !descendants.has(d.id)) {
          descendants.add(d.id);
          changed = true;
        }
      }
    }
    return allDecks.filter((d) => !descendants.has(d.id));
  }, [allDecks, deck]);

  const activeStyle = deck ? styles.find((s) => s.id === deck.styleId) : undefined;
  const cssValue =
    customCssDraft !== null
      ? customCssDraft
      : deck?.css?.trim()
        ? deck.css
        : (activeStyle?.cssSnippet ?? '');
  const deckFieldNames = useMemo(
    () => (deck ? resolveFieldNames(deck.cards, deck.fieldNames) : []),
    [deck]
  );

  const sampleCard: Flashcard = useMemo(() => {
    if (deck?.cards[0]) return deck.cards[0];
    const fallbackValues: Record<string, string> = {};
    const names = deckFieldNames.length ? deckFieldNames : [t('common.question'), t('common.answer')];
    names.forEach((name, idx) => {
      if (idx === 0) {
        fallbackValues[name] = t('deckEditor.sample.question');
      } else if (idx === 1) {
        fallbackValues[name] = t('deckEditor.sample.answer');
      } else if (/формул|formula|latex/i.test(name)) {
        fallbackValues[name] = '\\(J = J_c + m d^2\\)';
      } else if (/поясн|explanation|note|приміт/i.test(name)) {
        fallbackValues[name] = t('deckEditor.sample.explanation');
      } else if (/познач|symbol|літер/i.test(name)) {
        fallbackValues[name] = t('deckEditor.sample.symbols');
      } else {
        fallbackValues[name] = t('deckEditor.sample.fallback', { field: name });
      }
    });
    return { id: '__sample__', fieldNames: names, values: fallbackValues };
  }, [deck, deckFieldNames, t]);

  const samplePreview = useMemo(
    () =>
      buildPreviewRender({
        card: sampleCard,
        fieldNames: deckFieldNames,
        templates: deck?.templates,
        userCss: cssValue,
        frontHtml: activeStyle?.frontHtml,
        backHtml: activeStyle?.backHtml,
      }),
    [sampleCard, deckFieldNames, deck?.templates, cssValue, activeStyle?.frontHtml, activeStyle?.backHtml]
  );

  if (!deck) return null;

  const hasChildren = allDecks.some((d) => d.parentId === deck.id);

  const filteredCards = deck.cards.filter((c) => {
    const q = search.trim().toLowerCase();
    if (!q) return true;
    return Object.values(c.values).some((val) => val.toLowerCase().includes(q));
  });

  const handleCardUpdate = (cardId: string, fieldName: string, value: string) => {
    const nextCards = deck.cards.map((c) =>
      c.id === cardId ? { ...c, values: { ...c.values, [fieldName]: value } } : c
    );
    onUpdateDeck({
      ...deck,
      fieldNames: deckFieldNames,
      cards: nextCards,
      cardCount: nextCards.length,
    });
  };

  const handleAddCard = () => {
    const values: Record<string, string> = {};
    deckFieldNames.forEach((name, idx) => {
      if (idx === 0) values[name] = t('deckEditor.newQuestionPlaceholder');
      else if (idx === 1) values[name] = t('deckEditor.newAnswerPlaceholder');
      else values[name] = '';
    });
    const fresh: Flashcard = {
      id: crypto.randomUUID(),
      fieldNames: deckFieldNames,
      values,
    };
    const nextCards = [fresh, ...deck.cards];
    onUpdateDeck({
      ...deck,
      fieldNames: deckFieldNames,
      cards: nextCards,
      cardCount: nextCards.length,
      updatedAt: t('common.justNow'),
    });
  };

  const handleDeleteCard = (cardId: string) => {
    const nextCards = deck.cards.filter((c) => c.id !== cardId);
    onUpdateDeck({ ...deck, cards: nextCards, cardCount: nextCards.length });
  };

  return (
    <div
      className="fixed inset-0 z-50 flex items-center justify-center p-4 bg-black/55 backdrop-blur-xs"
      onClick={onClose}
    >
      <div
        onClick={(e) => e.stopPropagation()}
        className="w-full max-w-4xl max-h-[90dvh] flex flex-col bg-[#F9F9F7] dark:bg-[#191A1D] border border-black/[0.08] dark:border-white/[0.08] rounded-2xl shadow-2xl overflow-hidden"
      >
        {/* Header */}
        <div className="px-6 py-4 border-b border-black/[0.07] dark:border-white/[0.07] flex items-center justify-between gap-4 shrink-0">
          <div className="min-w-0">
            <h2 className="text-lg font-semibold text-[#18181B] dark:text-[#F1F3F4] truncate">
              {deck.title}
            </h2>
            <div className="mt-0.5 flex flex-wrap items-center gap-2 text-xs text-[#71717A] dark:text-[#8E929B]">
              <span className="tabular-nums">{fc(deck.cardCount, 'cards')}</span>
              <span aria-hidden="true">·</span>
              <span>{t('deckEditor.styleMeta', { name: activeStyle?.name ?? t('common.default') })}</span>
              <span aria-hidden="true">·</span>
              <span>{t('deckEditor.updatedMeta', { time: localizeStoredTimestamp(deck.updatedAt, lang) })}</span>
            </div>
          </div>

          <div className="flex items-center gap-2 shrink-0">
            {onEditWithAi && (
              <button
                type="button"
                onClick={() => {
                  onEditWithAi(deck);
                  onClose();
                }}
                className="inline-flex items-center gap-1.5 px-3 py-1.5 text-xs font-medium text-[#2563EB] dark:text-[#8AB4F8] bg-[#2563EB]/[0.08] dark:bg-[#8AB4F8]/[0.1] hover:bg-[#2563EB]/[0.14] dark:hover:bg-[#8AB4F8]/[0.18] rounded-lg transition-colors whitespace-nowrap"
              >
                <Sparkles className="w-3.5 h-3.5" aria-hidden="true" />
                <span className="hidden sm:inline">{t('deckEditor.editWithAi')}</span>
              </button>
            )}
            {deck.cards.length > 0 && (
              <button
                type="button"
                onClick={() =>
                  onPreviewCards(
                    deck.cards,
                    0,
                    cssValue,
                    deckFieldNames,
                    deck.templates,
                    activeStyle?.frontHtml,
                    activeStyle?.backHtml
                  )
                }
                className="inline-flex items-center gap-1.5 px-3 py-1.5 text-xs font-medium text-[#3F3F46] dark:text-[#D4D7DD] bg-white dark:bg-[#232428] border border-black/[0.08] dark:border-white/[0.08] hover:bg-black/[0.03] dark:hover:bg-white/[0.06] rounded-lg transition-colors whitespace-nowrap"
              >
                <Eye className="w-3.5 h-3.5" aria-hidden="true" />
                <span className="hidden sm:inline">{t('deckEditor.preview')}</span>
              </button>
            )}

            <button
              type="button"
              onClick={() => onExportDeck(deck, hasChildren && includeSubtreeExport)}
              className="inline-flex items-center gap-1.5 px-3.5 py-1.5 text-xs font-semibold text-white bg-[#18181B] dark:bg-[#E8EAED] dark:text-[#131314] hover:bg-[#2563EB] dark:hover:bg-white rounded-lg transition-colors whitespace-nowrap"
            >
              <Download className="w-3.5 h-3.5" aria-hidden="true" />
              <span>{t('sidebar.exportApkg')}</span>
            </button>

            <button
              type="button"
              onClick={onClose}
              aria-label={t('deckEditor.closeAria')}
              className="p-1.5 text-[#71717A] hover:text-[#18181B] dark:hover:text-white rounded-lg hover:bg-black/[0.05] dark:hover:bg-white/[0.07] transition-colors"
            >
              <X className="w-4 h-4" aria-hidden="true" />
            </button>
          </div>
        </div>

        {/* Clean tab bar */}
        <div className="px-6 border-b border-black/[0.07] dark:border-white/[0.07] flex items-center gap-6 shrink-0">
          {(
            [
              { id: 'cards', label: t('deckEditor.tab.cards', { count: deck.cards.length }) },
              { id: 'style', label: t('deckEditor.tab.style') },
              { id: 'settings', label: t('deckEditor.tab.settings') },
            ] as const
          ).map((item) => (
            <button
              key={item.id}
              type="button"
              onClick={() => {
                setTab(item.id);
                setTitleDraft(deck.title);
                setParentDraft(deck.parentId ?? '');
              }}
              className={`py-3 text-xs font-medium border-b-2 transition-colors whitespace-nowrap ${
                tab === item.id
                  ? 'border-[#2563EB] dark:border-[#8AB4F8] text-[#18181B] dark:text-white'
                  : 'border-transparent text-[#71717A] dark:text-[#8E929B] hover:text-[#18181B] dark:hover:text-white'
              }`}
            >
              <span className="tabular-nums">{item.label}</span>
            </button>
          ))}
        </div>

        {/* Body */}
        <div className="flex-1 overflow-y-auto overscroll-contain p-6">
          {tab === 'cards' && (
            <div className="space-y-4">
              <div className="flex flex-wrap items-center justify-between gap-3">
                <div className="relative flex-1 min-w-[220px] max-w-sm">
                  <Search
                    className="w-4 h-4 text-[#71717A] absolute left-3 top-1/2 -translate-y-1/2 pointer-events-none"
                    aria-hidden="true"
                  />
                  <input
                    type="text"
                    value={search}
                    onChange={(e) => setSearch(e.target.value)}
                    placeholder={t('deckEditor.searchCards')}
                    className="w-full pl-9 pr-3 py-2 text-xs bg-white dark:bg-[#202126] border border-black/[0.08] dark:border-white/[0.08] rounded-xl text-[#18181B] dark:text-[#E8EAED] focus:outline-none focus:border-[#2563EB]"
                  />
                </div>

                <button
                  type="button"
                  onClick={handleAddCard}
                  className="inline-flex items-center gap-1.5 px-3.5 py-2 text-xs font-medium text-[#18181B] dark:text-[#E8EAED] bg-white dark:bg-[#232428] border border-black/[0.08] dark:border-white/[0.08] hover:bg-black/[0.03] dark:hover:bg-white/[0.06] rounded-xl transition-colors whitespace-nowrap"
                >
                  <Plus className="w-3.5 h-3.5 text-[#2563EB] dark:text-[#8AB4F8]" aria-hidden="true" />
                  <span>{t('deckEditor.addCard')}</span>
                </button>
              </div>

              {filteredCards.length === 0 ? (
                <div className="py-12 text-center space-y-3">
                  <p className="text-sm text-[#71717A] dark:text-[#8E929B]">
                    {t('deckEditor.emptyDeck')}
                  </p>
                  <button
                    type="button"
                    onClick={handleAddCard}
                    className="inline-flex items-center gap-1.5 px-4 py-2 text-xs font-semibold text-white bg-[#18181B] dark:bg-[#E8EAED] dark:text-[#131314] rounded-xl"
                  >
                    <Plus className="w-3.5 h-3.5" aria-hidden="true" />
                    <span>{t('deckEditor.createFirstCard')}</span>
                  </button>
                </div>
              ) : (
                <div className="space-y-3">
                  {filteredCards.map((card, idx) => {
                    const rowFields = deckFieldNames.length
                      ? deckFieldNames
                      : resolveFieldNames([card]);
                    const primaryField = rowFields[0] ?? t('common.question');
                    const secondaryFields = rowFields.slice(1);
                    return (
                      <div
                        key={card.id}
                        className="rounded-xl bg-white dark:bg-[#202126] border border-black/[0.07] dark:border-white/[0.07] p-4 grid grid-cols-1 md:grid-cols-12 gap-4 items-start"
                      >
                        <div className="md:col-span-5 space-y-1">
                          <label className="text-[11px] text-[#71717A] dark:text-[#8E929B] tabular-nums">
                            {primaryField} · {idx + 1}
                          </label>
                          <textarea
                            rows={2}
                            value={card.values[primaryField] ?? ''}
                            onChange={(e) =>
                              handleCardUpdate(card.id, primaryField, e.target.value)
                            }
                            className="w-full bg-transparent font-serif text-sm text-[#18181B] dark:text-[#F1F3F4] focus:outline-none resize-none leading-snug"
                          />
                        </div>

                        <div className="md:col-span-6 space-y-2.5 md:border-l md:border-black/[0.06] md:dark:border-white/[0.06] md:pl-4">
                          {secondaryFields.map((fieldName, sIdx) => {
                            const val = card.values[fieldName] ?? '';
                            const isCompactField =
                              sIdx > 0 &&
                              (/формул|formula|tag|тег|код|code|hint|підказ/i.test(fieldName) ||
                                (val.length < 90 && !val.includes('\n')));
                            if (isCompactField) {
                              return (
                                <div key={fieldName} className="space-y-1">
                                  <label className="text-[11px] text-[#71717A] dark:text-[#8E929B]">
                                    {fieldName}
                                  </label>
                                  <input
                                    type="text"
                                    value={val}
                                    onChange={(e) =>
                                      handleCardUpdate(card.id, fieldName, e.target.value)
                                    }
                                    placeholder={`${fieldName}...`}
                                    className="w-full px-2.5 py-1 font-mono text-xs bg-black/[0.03] dark:bg-white/[0.04] rounded-lg text-[#2563EB] dark:text-[#8AB4F8] placeholder:text-[#A1A1AA] dark:placeholder:text-[#5E636E] focus:outline-none"
                                  />
                                </div>
                              );
                            }
                            return (
                              <div key={fieldName} className="space-y-1">
                                <label className="text-[11px] text-[#71717A] dark:text-[#8E929B]">
                                  {fieldName}
                                </label>
                                <textarea
                                  rows={sIdx === 0 ? 2 : 1}
                                  value={val}
                                  onChange={(e) =>
                                    handleCardUpdate(card.id, fieldName, e.target.value)
                                  }
                                  placeholder={`${fieldName}...`}
                                  className="w-full bg-transparent text-sm text-[#3F3F46] dark:text-[#D4D7DD] focus:outline-none resize-none leading-relaxed"
                                />
                              </div>
                            );
                          })}
                        </div>

                        <div className="md:col-span-1 flex justify-end">
                          <button
                            type="button"
                            onClick={() => handleDeleteCard(card.id)}
                            aria-label={t('deckEditor.deleteCardAria')}
                            className="p-1.5 text-[#71717A] hover:text-red-500 rounded-lg hover:bg-red-500/10 transition-colors"
                          >
                            <Trash2 className="w-4 h-4" aria-hidden="true" />
                          </button>
                        </div>
                      </div>
                    );
                  })}
                </div>
              )}
            </div>
          )}

          {tab === 'style' && (
            <div className="grid grid-cols-1 md:grid-cols-2 gap-6">
              <div className="space-y-3 min-w-0">
                <h3 className="text-xs font-medium text-[#71717A] dark:text-[#8E929B]">
                  {t('deckEditor.chooseTheme')}
                </h3>
                <div className="space-y-2">
                  {styles.map((style) => {
                    const selected = style.id === deck.styleId;
                    return (
                      <button
                        key={style.id}
                        type="button"
                        onClick={() => {
                          onUpdateDeck({
                            ...deck,
                            styleId: style.id,
                            css: style.cssSnippet,
                          });
                          setCustomCssDraft(null);
                        }}
                        className={`w-full text-left p-3.5 rounded-xl border transition-colors ${
                          selected
                            ? 'bg-white dark:bg-[#23252A] border-[#2563EB] dark:border-[#8AB4F8]'
                            : 'bg-white/60 dark:bg-[#202126] border-black/[0.07] dark:border-white/[0.07] hover:border-black/[0.15] dark:hover:border-white/[0.15]'
                        }`}
                      >
                        <div className="text-sm font-medium text-[#18181B] dark:text-[#F1F3F4]">
                          {style.name}
                        </div>
                        <div className="mt-1 text-xs text-[#71717A] dark:text-[#9AA0A6] leading-relaxed">
                          {describeStyleCss(style.cssSnippet, lang)}
                          {selected && (
                            <span className="text-[#2563EB] dark:text-[#8AB4F8]">
                              {' '}
                              {t('deckEditor.deckFieldsSuffix', { fields: fc(deckFieldNames.length, 'fields') })}
                            </span>
                          )}
                        </div>
                      </button>
                    );
                  })}
                </div>
              </div>

              <div className="space-y-4 min-w-0">
                <div className="space-y-2">
                  <div className="flex items-center justify-between gap-2">
                    <h3 className="text-xs font-medium text-[#71717A] dark:text-[#8E929B]">
                      {t('deckEditor.liveSample')}
                    </h3>
                    <div
                      className="inline-flex items-center rounded-lg bg-black/[0.05] dark:bg-white/[0.06] p-0.5 text-[11px]"
                      role="group"
                      aria-label={t('preview.ankiModeAria')}
                    >
                      <span className="px-1.5 text-[#71717A] dark:text-[#8E929B] font-medium">
                        Anki:
                      </span>
                      <button
                        type="button"
                        onClick={() => setAnkiNightMode(false)}
                        className={`inline-flex items-center gap-1 px-2 py-0.5 rounded-md transition-colors ${
                          !ankiNightMode
                            ? 'bg-white dark:bg-[#2A2C32] text-[#18181B] dark:text-white font-medium shadow-xs'
                            : 'text-[#71717A] dark:text-[#9AA0A6]'
                        }`}
                      >
                        <Sun className="w-3 h-3" aria-hidden="true" />
                        {t('preview.day')}
                      </button>
                      <button
                        type="button"
                        onClick={() => setAnkiNightMode(true)}
                        className={`inline-flex items-center gap-1 px-2 py-0.5 rounded-md transition-colors ${
                          ankiNightMode
                            ? 'bg-white dark:bg-[#2A2C32] text-[#18181B] dark:text-white font-medium shadow-xs'
                            : 'text-[#71717A] dark:text-[#9AA0A6]'
                        }`}
                      >
                        <Moon className="w-3 h-3" aria-hidden="true" />
                        {t('preview.night')}
                      </button>
                    </div>
                  </div>
                  <div className="p-4 sm:p-5 rounded-xl bg-white dark:bg-[#1B1C20] border border-black/[0.08] dark:border-white/[0.08] space-y-3.5">
                    <div className="space-y-1.5">
                      <div
                        className="text-[11px] font-medium pl-0.5 text-left"
                        style={{ color: activeStyle?.accentHex }}
                      >
                        {t('deckEditor.frontSide')}
                      </div>
                      <div className="w-full rounded-lg overflow-hidden border border-black/[0.08] dark:border-white/[0.08]">
                        <AnkiCardFrame
                          html={samplePreview.frontHtml}
                          css={cssValue}
                          nightMode={ankiNightMode}
                          virtualWidth={960}
                          title={t('deckEditor.frontFrameTitle')}
                          className="w-full h-[210px]"
                        />
                      </div>
                    </div>

                    <div className="pt-2.5 border-t border-black/[0.06] dark:border-white/[0.06] space-y-1.5">
                      <div
                        className="text-[11px] font-medium pl-0.5 text-left"
                        style={{ color: activeStyle?.accentHex }}
                      >
                        {t('deckEditor.backSide')}
                      </div>
                      <div className="w-full rounded-lg overflow-hidden border border-black/[0.08] dark:border-white/[0.08]">
                        <AnkiCardFrame
                          html={samplePreview.backHtml}
                          css={cssValue}
                          nightMode={ankiNightMode}
                          virtualWidth={960}
                          title={t('deckEditor.backFrameTitle')}
                          className="w-full h-[310px]"
                        />
                      </div>
                    </div>
                  </div>
                </div>

                <div className="space-y-2">
                  <div className="flex items-center justify-between gap-2 flex-wrap">
                    <h3 className="text-xs font-medium text-[#71717A] dark:text-[#8E929B]">
                      {t('deckEditor.cssRules')}
                    </h3>
                    {activeStyle && (onUploadStyleBackground || onRemoveStyleBackground) && (
                      <div className="flex items-center gap-1.5">
                        <input
                          ref={bgInputRef}
                          type="file"
                          accept="image/png,image/jpeg,image/webp"
                          className="hidden"
                          onChange={async (e) => {
                            const file = e.target.files?.[0];
                            e.target.value = '';
                            if (!file || !onUploadStyleBackground) return;
                            setBgBusy(true);
                            try {
                              const updated = await onUploadStyleBackground(activeStyle.id, file);
                              if (updated) setCustomCssDraft(null);
                            } finally {
                              setBgBusy(false);
                            }
                          }}
                        />
                        {onUploadStyleBackground && (
                          <button
                            type="button"
                            disabled={bgBusy}
                            onClick={() => bgInputRef.current?.click()}
                            className="inline-flex items-center gap-1 px-2 py-1 text-[11px] font-medium text-[#3F3F46] dark:text-[#D4D7DD] bg-white dark:bg-[#232428] border border-black/[0.08] dark:border-white/[0.08] hover:bg-black/[0.03] dark:hover:bg-white/[0.06] rounded-lg transition-colors disabled:opacity-50"
                          >
                            <ImagePlus className="w-3 h-3" aria-hidden="true" />
                            <span>{bgBusy ? t('deckEditor.uploading') : t('deckEditor.uploadBg')}</span>
                          </button>
                        )}
                        {onRemoveStyleBackground && cssValue.includes('/api/style-media/') && (
                          <button
                            type="button"
                            disabled={bgBusy}
                            onClick={async () => {
                              setBgBusy(true);
                              try {
                                const updated = await onRemoveStyleBackground(activeStyle.id);
                                if (updated) setCustomCssDraft(null);
                              } finally {
                                setBgBusy(false);
                              }
                            }}
                            className="inline-flex items-center gap-1 px-2 py-1 text-[11px] font-medium text-red-600 dark:text-red-400 bg-red-500/10 hover:bg-red-500/15 rounded-lg transition-colors disabled:opacity-50"
                          >
                            <Trash2 className="w-3 h-3" aria-hidden="true" />
                            <span>{t('deckEditor.removeBg')}</span>
                          </button>
                        )}
                      </div>
                    )}
                  </div>
                  <textarea
                    rows={5}
                    value={cssValue}
                    onChange={(e) => setCustomCssDraft(e.target.value)}
                    onBlur={() => {
                      if (customCssDraft !== null && customCssDraft !== (deck.css ?? '')) {
                        onUpdateDeck({ ...deck, css: customCssDraft });
                      }
                    }}
                    className="w-full p-3.5 rounded-xl bg-[#131417] text-[#D4D7DD] font-mono text-xs leading-relaxed border border-white/[0.07] focus:outline-none focus:border-[#8AB4F8]"
                  />
                </div>
              </div>
            </div>
          )}

          {tab === 'settings' && (
            <div className="max-w-lg space-y-6">
              <div className="space-y-2">
                <label className="text-xs font-medium text-[#52525B] dark:text-[#9AA0A6]">
                  {t('deckEditor.deckTitleLabel')}
                </label>
                <div className="flex items-center gap-2">
                  <input
                    type="text"
                    value={titleDraft}
                    onChange={(e) => setTitleDraft(e.target.value)}
                    className="flex-1 px-3.5 py-2 text-sm bg-white dark:bg-[#202126] border border-black/[0.08] dark:border-white/[0.08] rounded-xl text-[#18181B] dark:text-[#F1F3F4] focus:outline-none focus:border-[#2563EB]"
                  />
                  <button
                    type="button"
                    onClick={() => {
                      if (titleDraft.trim()) {
                        onUpdateDeck({ ...deck, title: titleDraft.trim() });
                      }
                    }}
                    className="px-4 py-2 text-xs font-semibold text-white bg-[#18181B] dark:bg-[#E8EAED] dark:text-[#131314] rounded-xl hover:bg-[#2563EB] dark:hover:bg-white transition-colors"
                  >
                    {t('common.save')}
                  </button>
                </div>
              </div>

              <div className="space-y-2">
                <label
                  htmlFor="deck-parent-select"
                  className="text-xs font-medium text-[#52525B] dark:text-[#9AA0A6]"
                >
                  {t('deckEditor.parentDeckLabel')}
                </label>
                <select
                  id="deck-parent-select"
                  value={parentDraft}
                  onChange={(e) => {
                    const nextParent = e.target.value || null;
                    setParentDraft(e.target.value);
                    onUpdateDeck({ ...deck, parentId: nextParent });
                  }}
                  className="w-full px-3.5 py-2 text-sm bg-white dark:bg-[#202126] border border-black/[0.08] dark:border-white/[0.08] rounded-xl text-[#18181B] dark:text-[#F1F3F4] focus:outline-none focus:border-[#2563EB]"
                >
                  <option value="">{t('saveDeck.rootOption')}</option>
                  {validParents.map((p) => (
                    <option key={p.id} value={p.id}>
                      {p.title}
                    </option>
                  ))}
                </select>
              </div>

              {hasChildren && (
                <div className="pt-4 border-t border-black/[0.07] dark:border-white/[0.07] flex items-center justify-between gap-4">
                  <div>
                    <div className="text-sm font-medium text-[#18181B] dark:text-[#F1F3F4]">
                      {t('deckEditor.exportSubtreeTitle')}
                    </div>
                    <div className="text-xs text-[#71717A] dark:text-[#8E929B]">
                      {t('deckEditor.exportSubtreeSub')}
                    </div>
                  </div>
                  <button
                    type="button"
                    role="switch"
                    aria-checked={includeSubtreeExport}
                    onClick={() => setIncludeSubtreeExport((v) => !v)}
                    className={`relative inline-flex h-6 w-11 items-center rounded-full transition-colors ${
                      includeSubtreeExport
                        ? 'bg-[#2563EB] dark:bg-[#8AB4F8]'
                        : 'bg-black/15 dark:bg-white/15'
                    }`}
                  >
                    <span
                      className={`inline-block h-4 w-4 transform rounded-full bg-white dark:bg-[#131314] transition-transform ${
                        includeSubtreeExport ? 'translate-x-6' : 'translate-x-1'
                      }`}
                    />
                  </button>
                </div>
              )}

              <div className="pt-5 border-t border-black/[0.07] dark:border-white/[0.07] flex items-center justify-between gap-4">
                <div>
                  <div className="text-sm font-medium text-[#18181B] dark:text-[#F1F3F4]">
                    {t('deckEditor.deleteDeckTitle')}
                  </div>
                  <div className="text-xs text-[#71717A] dark:text-[#8E929B]">
                    {t('deckEditor.deleteDeckSub')}
                  </div>
                </div>
                <button
                  type="button"
                  onClick={() => onRequestDeleteDeck(deck)}
                  className="px-3.5 py-2 text-xs font-medium text-red-600 dark:text-red-400 bg-red-500/10 hover:bg-red-500/20 rounded-xl transition-colors whitespace-nowrap"
                >
                  {t('common.delete')}
                </button>
              </div>
            </div>
          )}
        </div>
      </div>
    </div>
  );
}
