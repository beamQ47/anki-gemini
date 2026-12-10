import { useEffect, useMemo, useRef, useState } from 'react';
import { ArrowDown, ArrowUp, Check, ChevronDown, Clock, GripVertical, HelpCircle, ImagePlus, Pencil, Plus, RefreshCw, RotateCcw, Search, Sparkles, Square, Trash2, X } from 'lucide-react';
import { buildPreviewRender, describeStyleCss } from '../lib/anki';
import type { AvailableModelSpec, ModeChainInfo, ProviderAvailability } from '../lib/api';
import {
  isQuotaModelReason,
  localizeModelReason,
  localizeProcessEvent,
  localizeQuotaHint,
  useI18n,
  type TranslationKey,
} from '../lib/i18n';
import { formatModelCapabilities, formatModelDisplayName, formatQuotaReset } from '../lib/modelDisplay';
import { AnkiCardFrame } from './AnkiCardFrame';
import type { BrainMode, CardStyle, Flashcard, ModelChainEntry, ProcessEvent } from './types';

interface StylesModalProps {
  isDark?: boolean;
  open: boolean;
  styles: CardStyle[];
  selectedStyleId: string;
  onSelectStyle: (id: string) => void;
  onCreateStyle: (style: Omit<CardStyle, 'id'>) => void;
  onUpdateStyle: (style: CardStyle) => void;
  onDeleteStyle: (styleId: string) => void;
  onEditWithAi?: (style: CardStyle) => void;
  onUploadStyleBackground?: (styleId: string, file: File) => Promise<CardStyle | null>;
  onRemoveStyleBackground?: (styleId: string) => Promise<CardStyle | null>;
  onClose: () => void;
}

const ACCENT_SWATCHES = ['#4F7CFF', '#10B981', '#D97757', '#8AB4F8', '#EAB308'];

export function StylesModal({
  isDark = false,
  open,
  styles,
  selectedStyleId,
  onSelectStyle,
  onCreateStyle,
  onUpdateStyle,
  onDeleteStyle,
  onEditWithAi,
  onUploadStyleBackground,
  onRemoveStyleBackground,
  onClose,
}: StylesModalProps) {
  const { lang, t } = useI18n();
  const [editingId, setEditingId] = useState<string | 'new' | null>(null);
  const [nameDraft, setNameDraft] = useState('');
  const [descDraft, setDescDraft] = useState('');
  const [accentDraft, setAccentDraft] = useState('#4F7CFF');
  const [cssDraft, setCssDraft] = useState('');
  const [bgBusy, setBgBusy] = useState(false);
  const bgInputRef = useRef<HTMLInputElement | null>(null);

  const styleSampleCard = useMemo<Flashcard>(() => {
    const qField = t('common.question');
    const aField = t('common.answer');
    const fField = t('common.formula');
    return {
      id: 'style-sample-card',
      fieldNames: [qField, aField, fField],
      values: {
        [qField]: t('deckEditor.sample.question'),
        [aField]: t('styles.sampleAnswerShort'),
        [fField]: '\\(J = J_c + m d^2\\)',
      },
    };
  }, [t]);

  const sampleFrontHtml = useMemo(
    () =>
      buildPreviewRender({
        card: styleSampleCard,
        fieldNames: styleSampleCard.fieldNames,
      }).frontHtml,
    [styleSampleCard]
  );

  if (!open) return null;

  const startCreate = () => {
    setEditingId('new');
    setNameDraft('');
    setDescDraft('');
    setAccentDraft('#4F7CFF');
    setCssDraft(
      `.card { font-family: "Manrope", sans-serif; line-height: 1.6; }\n.question { font-family: "Lora", serif; font-size: 19px; }\n.formula { font-family: "JetBrains Mono", monospace; }`
    );
  };

  const startEdit = (style: CardStyle) => {
    setEditingId(style.id);
    setNameDraft(style.name);
    setDescDraft(style.description);
    setAccentDraft(style.accentHex);
    setCssDraft(style.cssSnippet);
  };

  const handleSaveEditor = (e: React.FormEvent) => {
    e.preventDefault();
    if (!nameDraft.trim()) return;
    if (editingId === 'new') {
      onCreateStyle({
        name: nameDraft.trim(),
        description: descDraft.trim() || t('styles.defaultDesc'),
        accentHex: accentDraft,
        surfacePreview: 'editorial',
        cssSnippet: cssDraft,
      });
    } else if (editingId) {
      const existing = styles.find((s) => s.id === editingId);
      if (existing) {
        onUpdateStyle({
          ...existing,
          name: nameDraft.trim(),
          description: descDraft.trim() || existing.description,
          accentHex: accentDraft,
          cssSnippet: cssDraft,
        });
      }
    }
    setEditingId(null);
  };

  return (
    <div
      className="fixed inset-0 z-50 flex items-center justify-center p-4 bg-black/55 backdrop-blur-xs"
      onClick={onClose}
    >
      <div
        onClick={(e) => e.stopPropagation()}
        className="w-full max-w-2xl bg-[#F9F9F7] dark:bg-[#191A1D] border border-black/[0.08] dark:border-white/[0.08] rounded-2xl shadow-2xl overflow-hidden flex flex-col max-h-[88dvh]"
      >
        <div className="px-6 py-4 border-b border-black/[0.07] dark:border-white/[0.07] flex items-center justify-between gap-4 shrink-0">
          <div>
            <h2 className="text-base font-semibold text-[#18181B] dark:text-[#F1F3F4]">
              {editingId === 'new'
                ? t('styles.newTitle')
                : editingId
                  ? t('styles.editTitle')
                  : t('styles.libraryTitle')}
            </h2>
            <p className="text-xs text-[#71717A] dark:text-[#8E929B]">
              {editingId ? t('styles.editSubtitle') : t('styles.librarySubtitle')}
            </p>
          </div>

          <div className="flex items-center gap-2 shrink-0">
            {!editingId && (
              <button
                type="button"
                onClick={startCreate}
                className="inline-flex items-center gap-1.5 px-3 py-1.5 text-xs font-semibold text-white bg-[#18181B] dark:bg-[#E8EAED] dark:text-[#131314] hover:bg-[#2563EB] dark:hover:bg-white rounded-lg transition-colors whitespace-nowrap"
              >
                <Plus className="w-3.5 h-3.5" aria-hidden="true" />
                <span>{t('styles.newButton')}</span>
              </button>
            )}
            <button
              type="button"
              onClick={onClose}
              aria-label={t('common.close')}
              className="p-1.5 text-[#71717A] hover:text-[#18181B] dark:hover:text-white rounded-lg hover:bg-black/[0.05] dark:hover:bg-white/[0.07]"
            >
              <X className="w-4 h-4" aria-hidden="true" />
            </button>
          </div>
        </div>

        {editingId ? (
          <form onSubmit={handleSaveEditor} className="p-6 space-y-4 overflow-y-auto overscroll-contain">
            <div className="grid grid-cols-1 sm:grid-cols-2 gap-4">
              <div className="space-y-1.5">
                <label className="text-xs font-medium text-[#52525B] dark:text-[#9AA0A6]">
                  {t('styles.nameLabel')}
                </label>
                <input
                  type="text"
                  required
                  value={nameDraft}
                  onChange={(e) => setNameDraft(e.target.value)}
                  placeholder={t('styles.namePlaceholder')}
                  className="w-full px-3 py-2 text-sm bg-white dark:bg-[#202126] border border-black/[0.09] dark:border-white/[0.09] rounded-xl text-[#18181B] dark:text-[#F1F3F4] focus:outline-none focus:border-[#2563EB]"
                />
              </div>

              <div className="space-y-1.5">
                <label className="text-xs font-medium text-[#52525B] dark:text-[#9AA0A6]">
                  {t('styles.accentLabel')}
                </label>
                <div className="flex items-center gap-2 pt-1">
                  {ACCENT_SWATCHES.map((hex) => (
                    <button
                      key={hex}
                      type="button"
                      onClick={() => setAccentDraft(hex)}
                      aria-label={t('styles.colorAria', { hex })}
                      style={{ backgroundColor: hex }}
                      className={`w-7 h-7 rounded-lg transition-transform ${
                        accentDraft === hex
                          ? 'ring-2 ring-offset-2 ring-[#2563EB] dark:ring-offset-[#191A1D] scale-105'
                          : 'opacity-80 hover:opacity-100'
                      }`}
                    />
                  ))}
                </div>
              </div>
            </div>

            <div className="space-y-1.5">
              <label className="text-xs font-medium text-[#52525B] dark:text-[#9AA0A6]">
                {t('styles.descLabel')}
              </label>
              <input
                type="text"
                value={descDraft}
                onChange={(e) => setDescDraft(e.target.value)}
                placeholder={t('styles.descPlaceholder')}
                className="w-full px-3 py-2 text-sm bg-white dark:bg-[#202126] border border-black/[0.09] dark:border-white/[0.09] rounded-xl text-[#18181B] dark:text-[#F1F3F4] focus:outline-none focus:border-[#2563EB]"
              />
            </div>

            <div className="space-y-1.5">
              <div className="flex items-center justify-between gap-2 flex-wrap">
                <label className="text-xs font-medium text-[#52525B] dark:text-[#9AA0A6]">
                  {t('styles.cssLabel')}
                </label>
                {editingId !== 'new' && (onUploadStyleBackground || onRemoveStyleBackground) && (
                  <div className="flex items-center gap-1.5">
                    <input
                      ref={bgInputRef}
                      type="file"
                      accept="image/png,image/jpeg,image/webp"
                      className="hidden"
                      onChange={async (e) => {
                        const file = e.target.files?.[0];
                        e.target.value = '';
                        if (!file || !onUploadStyleBackground || !editingId || editingId === 'new') return;
                        setBgBusy(true);
                        try {
                          const updated = await onUploadStyleBackground(editingId, file);
                          if (updated) setCssDraft(updated.cssSnippet);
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
                        className="inline-flex items-center gap-1 px-2.5 py-1 text-[11px] font-medium text-[#3F3F46] dark:text-[#D4D7DD] bg-white dark:bg-[#232428] border border-black/[0.08] dark:border-white/[0.08] hover:bg-black/[0.03] dark:hover:bg-white/[0.06] rounded-lg transition-colors disabled:opacity-50"
                      >
                        <ImagePlus className="w-3 h-3" aria-hidden="true" />
                        <span>{bgBusy ? t('deckEditor.uploading') : t('deckEditor.uploadBg')}</span>
                      </button>
                    )}
                    {onRemoveStyleBackground && cssDraft.includes('/api/style-media/') && (
                      <button
                        type="button"
                        disabled={bgBusy}
                        onClick={async () => {
                          if (!editingId || editingId === 'new') return;
                          setBgBusy(true);
                          try {
                            const updated = await onRemoveStyleBackground(editingId);
                            if (updated) setCssDraft(updated.cssSnippet);
                          } finally {
                            setBgBusy(false);
                          }
                        }}
                        className="inline-flex items-center gap-1 px-2.5 py-1 text-[11px] font-medium text-red-600 dark:text-red-400 bg-red-500/10 hover:bg-red-500/15 rounded-lg transition-colors disabled:opacity-50"
                      >
                        <Trash2 className="w-3 h-3" aria-hidden="true" />
                        <span>{t('deckEditor.removeBg')}</span>
                      </button>
                    )}
                  </div>
                )}
              </div>
              <textarea
                rows={6}
                value={cssDraft}
                onChange={(e) => setCssDraft(e.target.value)}
                className="w-full p-3.5 font-mono text-xs bg-[#131417] text-[#E8EAED] border border-white/[0.08] rounded-xl focus:outline-none focus:border-[#8AB4F8] leading-relaxed"
              />
            </div>

            <div className="pt-2 flex items-center justify-end gap-2">
              <button
                type="button"
                onClick={() => setEditingId(null)}
                className="px-4 py-2 text-xs font-medium text-[#52525B] dark:text-[#9AA0A6] hover:text-[#18181B] dark:hover:text-white rounded-xl"
              >
                {t('common.back')}
              </button>
              <button
                type="submit"
                className="px-4 py-2 text-xs font-semibold text-white bg-[#18181B] dark:bg-[#E8EAED] dark:text-[#131314] hover:bg-[#2563EB] dark:hover:bg-white rounded-xl transition-colors"
              >
                {t('styles.saveStyle')}
              </button>
            </div>
          </form>
        ) : (
          <div className="p-6 grid grid-cols-1 sm:grid-cols-2 gap-3.5 overflow-y-auto overscroll-contain">
            {styles.map((style) => {
              const active = style.id === selectedStyleId;
              return (
                <div
                  key={style.id}
                  role="button"
                  tabIndex={0}
                  onClick={() => {
                    onSelectStyle(style.id);
                    onClose();
                  }}
                  onKeyDown={(e) => {
                    if (e.key === 'Enter' || e.key === ' ') {
                      e.preventDefault();
                      onSelectStyle(style.id);
                      onClose();
                    }
                  }}
                  className={`group text-left p-4 rounded-xl border transition-colors flex flex-col justify-between gap-4 cursor-pointer ${
                    active
                      ? 'bg-white dark:bg-[#23252A] border-[#2563EB] dark:border-[#8AB4F8]'
                      : 'bg-white/70 dark:bg-[#1E1F23] border-black/[0.07] dark:border-white/[0.07] hover:border-black/[0.16] dark:hover:border-white/[0.16]'
                  }`}
                >
                  <div className="space-y-1.5">
                    <div className="flex items-center justify-between gap-2">
                      <span className="text-sm font-semibold text-[#18181B] dark:text-[#F1F3F4] truncate">
                        {style.name}
                      </span>
                      <div className="flex items-center gap-1 shrink-0">
                        {onEditWithAi && (
                          <button
                            type="button"
                            title={t('deckEditor.editWithAi')}
                            onClick={(e) => {
                              e.stopPropagation();
                              onEditWithAi(style);
                              onClose();
                            }}
                            className="p-1 text-[#2563EB] dark:text-[#8AB4F8] hover:bg-[#2563EB]/10 dark:hover:bg-[#8AB4F8]/15 rounded-md"
                          >
                            <Sparkles className="w-3.5 h-3.5" aria-hidden="true" />
                          </button>
                        )}
                        <button
                          type="button"
                          title={t('styles.editTitle')}
                          onClick={(e) => {
                            e.stopPropagation();
                            startEdit(style);
                          }}
                          className="p-1 text-[#71717A] hover:text-[#18181B] dark:hover:text-white rounded-md hover:bg-black/[0.05] dark:hover:bg-white/[0.08]"
                        >
                          <Pencil className="w-3.5 h-3.5" aria-hidden="true" />
                        </button>
                        {styles.length > 1 && (
                          <button
                            type="button"
                            title={t('styles.deleteStyle')}
                            onClick={(e) => {
                              e.stopPropagation();
                              onDeleteStyle(style.id);
                            }}
                            className="p-1 text-[#71717A] hover:text-red-500 rounded-md hover:bg-red-500/10"
                          >
                            <Trash2 className="w-3.5 h-3.5" aria-hidden="true" />
                          </button>
                        )}
                        {active && (
                          <Check
                            className="w-4 h-4 text-[#2563EB] dark:text-[#8AB4F8] ml-0.5"
                            aria-hidden="true"
                          />
                        )}
                      </div>
                    </div>
                    <p className="text-xs text-[#71717A] dark:text-[#9AA0A6] leading-relaxed">
                      {style.description || describeStyleCss(style.cssSnippet, lang)}
                    </p>
                  </div>

                  <div className="rounded-lg p-3 bg-[#F4F4F0] dark:bg-[#141518] border border-black/[0.05] dark:border-white/[0.05] space-y-2">
                    <div className="text-[11px] font-medium" style={{ color: style.accentHex }}>
                      {t('styles.cardSample')}
                    </div>
                    <div className="w-full rounded-md overflow-hidden border border-black/[0.06] dark:border-white/[0.06]">
                      <AnkiCardFrame
                        html={
                          style.frontHtml?.trim()
                            ? buildPreviewRender({
                                card: styleSampleCard,
                                fieldNames: styleSampleCard.fieldNames,
                                frontHtml: style.frontHtml,
                                backHtml: style.backHtml,
                              }).frontHtml
                            : sampleFrontHtml
                        }
                        css={style.cssSnippet}
                        nightMode={isDark}
                        virtualWidth={960}
                        title={t('styles.sampleFrameTitle', { name: style.name })}
                        interactive={false}
                        className="w-full h-[150px]"
                      />
                    </div>
                  </div>
                </div>
              );
            })}
          </div>
        )}
      </div>
    </div>
  );
}

const MODE_TABS: Array<{ id: BrainMode; labelKey: TranslationKey; hintKey: TranslationKey }> = [
  { id: 'universal', labelKey: 'process.tab.universal', hintKey: 'process.tab.universalHint' },
  { id: 'style', labelKey: 'process.tab.style', hintKey: 'process.tab.styleHint' },
  { id: 'deck', labelKey: 'process.tab.deck', hintKey: 'process.tab.deckHint' },
  { id: 'import', labelKey: 'process.tab.import', hintKey: 'process.tab.importHint' },
];

function providerBadgeStyle(provider?: string): { label: string; cls: string } {
  if (provider === 'groq') {
    return {
      label: 'Groq',
      cls: 'bg-orange-500/12 text-orange-700 dark:bg-orange-400/15 dark:text-orange-300',
    };
  }
  if (provider === 'openrouter') {
    return {
      label: 'OpenRouter',
      cls: 'bg-violet-500/12 text-violet-700 dark:bg-violet-400/15 dark:text-violet-300',
    };
  }
  return {
    label: 'Gemini',
    cls: 'bg-blue-500/12 text-blue-700 dark:bg-blue-400/15 dark:text-blue-300',
  };
}

function inferProvider(name: string): 'gemini' | 'groq' | 'openrouter' {
  const lower = name.toLowerCase();
  if (lower.startsWith('groq/')) return 'groq';
  if (lower.startsWith('openrouter/')) return 'openrouter';
  return 'gemini';
}

interface ProcessDrawerProps {
  open: boolean;
  onClose: () => void;
  isGenerating: boolean;
  onCancelGeneration: () => void;
  events?: ProcessEvent[];
  modelChain?: ModelChainEntry[];
  activeModel?: string;
  activeBrainMode?: BrainMode;
  elapsedMs?: number;
  isCustomChain?: boolean;
  savingChain?: boolean;
  modeChains?: Record<BrainMode, ModeChainInfo>;
  availableModels?: AvailableModelSpec[];
  providers?: ProviderAvailability;
  loadingAvailableModels?: boolean;
  onRefreshAvailableModels?: (force?: boolean) => void;
  onUpdateModelChain?: (models: Array<{ name: string; enabled: boolean }>, mode: BrainMode) => void;
  onResetModelChain?: (mode: BrainMode) => void;
}

export function ProcessDrawer({
  open,
  onClose,
  isGenerating,
  onCancelGeneration,
  events = [],
  modelChain = [],
  activeModel = 'gemini-4-hydrogen',
  activeBrainMode = 'universal',
  elapsedMs = 0,
  isCustomChain = false,
  savingChain = false,
  modeChains,
  availableModels = [],
  providers,
  loadingAvailableModels = false,
  onRefreshAvailableModels,
  onUpdateModelChain,
  onResetModelChain,
}: ProcessDrawerProps) {
  const { lang, t } = useI18n();
  const [selectedMode, setSelectedMode] = useState<BrainMode>(activeBrainMode);
  const [dragIndex, setDragIndex] = useState<number | null>(null);
  const [pickerOpen, setPickerOpen] = useState(false);
  const [pickerProvider, setPickerProvider] = useState<'all' | 'gemini' | 'groq' | 'openrouter'>('all');
  const [pickerSearch, setPickerSearch] = useState('');
  const [guideOpen, setGuideOpen] = useState(false);
  const [nowMs, setNowMs] = useState(() => Date.now());

  useEffect(() => {
    if (open) {
      setSelectedMode(activeBrainMode);
    }
  }, [open, activeBrainMode]);

  useEffect(() => {
    if (!open) return;
    setNowMs(Date.now());
    const timer = window.setInterval(() => {
      setNowMs(Date.now());
    }, 1000);
    return () => window.clearInterval(timer);
  }, [open]);

  const liveStatusByName = useMemo(() => {
    const map = new Map<string, ModelChainEntry>();
    for (const entry of modelChain) {
      map.set(entry.name, entry);
    }
    return map;
  }, [modelChain]);

  const displayedChain: ModelChainEntry[] = useMemo(() => {
    const modeInfo = modeChains?.[selectedMode];
    const isLiveMode = selectedMode === activeBrainMode;
    if (isLiveMode && isGenerating && modelChain.length > 0) {
      return modelChain;
    }
    if (modeInfo && modeInfo.models.length > 0) {
      return modeInfo.models.map((m, idx) => {
        const live = isLiveMode ? liveStatusByName.get(m.name) : undefined;
        const provider = m.provider || live?.provider || inferProvider(m.name);
        const modelTier = m.tier || live?.modelTier;
        const hint = localizeQuotaHint(
          m.quota_hint ||
            (provider === 'groq' ? 'Groq Free' : provider === 'openrouter' ? 'OpenRouter Free' : 'Gemini Free'),
          lang
        );
        const roleLabel = idx === 0 ? t('process.primary') : t('process.fallbackLabel', { n: idx });
        return {
          id: `${selectedMode}-${idx}`,
          name: m.name,
          provider,
          modelTier,
          tier: `${roleLabel} · ${hint}`,
          state: live?.state || (m.enabled ? 'ready' : 'skipped'),
          enabled: m.enabled,
          reason: live?.reason ?? (!m.enabled ? t('process.disabledByUser') : null),
          latencyMs: live?.latencyMs,
          elapsedMs: live?.elapsedMs,
          quotaStatus: live?.quotaStatus ?? m.quota_status ?? null,
        };
      });
    }
    return modelChain;
  }, [modeChains, selectedMode, activeBrainMode, isGenerating, modelChain, liveStatusByName, t, lang]);

  const currentModeIsCustom = modeChains?.[selectedMode]?.is_custom ?? (selectedMode === activeBrainMode ? isCustomChain : false);

  const existingNames = useMemo(
    () => new Set(displayedChain.map((m) => m.name)),
    [displayedChain]
  );

  const filteredCatalog = useMemo(() => {
    const q = pickerSearch.trim().toLowerCase();
    return availableModels.filter((m) => {
      if (existingNames.has(m.id)) return false;
      if (pickerProvider !== 'all' && m.provider !== pickerProvider) return false;
      if (
        q &&
        !formatModelDisplayName(m.id).toLowerCase().includes(q) &&
        !m.id.toLowerCase().includes(q) &&
        !m.provider.toLowerCase().includes(q)
      ) {
        return false;
      }
      return true;
    });
  }, [availableModels, existingNames, pickerProvider, pickerSearch]);

  const commitOrder = (next: ModelChainEntry[]) => {
    if (!onUpdateModelChain || next.length === 0) return;
    onUpdateModelChain(
      next.map((m) => ({
        name: m.name,
        enabled: m.enabled !== false,
      })),
      selectedMode
    );
  };

  const handleMoveModel = (index: number, delta: -1 | 1) => {
    const target = index + delta;
    if (target < 0 || target >= displayedChain.length) return;
    const copy = [...displayedChain];
    const [moved] = copy.splice(index, 1);
    copy.splice(target, 0, moved);
    commitOrder(copy);
  };

  const handleDropModel = (targetIndex: number) => {
    if (dragIndex === null || dragIndex === targetIndex) {
      setDragIndex(null);
      return;
    }
    const copy = [...displayedChain];
    const [moved] = copy.splice(dragIndex, 1);
    copy.splice(targetIndex, 0, moved);
    setDragIndex(null);
    commitOrder(copy);
  };

  const handleToggleModel = (index: number) => {
    const enabledCount = displayedChain.filter((m) => m.enabled !== false).length;
    const target = displayedChain[index];
    if (!target) return;
    const nextEnabled = target.enabled === false;
    if (!nextEnabled && enabledCount <= 1) return;
    const copy = displayedChain.map((m, idx) =>
      idx === index ? { ...m, enabled: nextEnabled } : m
    );
    commitOrder(copy);
  };

  const handleRemoveModel = (index: number) => {
    if (displayedChain.length <= 1) return;
    const target = displayedChain[index];
    const enabledCount = displayedChain.filter((m) => m.enabled !== false).length;
    if (target?.enabled !== false && enabledCount <= 1) return;
    const copy = displayedChain.filter((_, idx) => idx !== index);
    commitOrder(copy);
  };

  const handleAddModel = (spec: AvailableModelSpec) => {
    if (!onUpdateModelChain || existingNames.has(spec.id)) return;
    const next = [
      ...displayedChain.map((m) => ({ name: m.name, enabled: m.enabled !== false })),
      { name: spec.id, enabled: true },
    ];
    onUpdateModelChain(next, selectedMode);
  };

  const activeTabMeta = MODE_TABS.find((t) => t.id === selectedMode) || MODE_TABS[0];

  if (!open) return null;

  return (
    <div
      className="fixed inset-0 z-50 flex justify-end bg-black/45 backdrop-blur-[1px]"
      onClick={onClose}
    >
      <aside
        onClick={(e) => e.stopPropagation()}
        className="w-full max-w-md h-full bg-[#F9F9F7] dark:bg-[#18191C] border-l border-black/[0.08] dark:border-white/[0.08] flex flex-col shadow-2xl"
      >
        <div className="px-5 py-4 border-b border-black/[0.07] dark:border-white/[0.07] flex items-center justify-between gap-3">
          <div>
            <h2 className="text-sm font-semibold text-[#18181B] dark:text-[#F1F3F4]">
              {t('process.title')}
            </h2>
            <p className="text-xs text-[#71717A] dark:text-[#8E929B]">
              {t('process.statusLabel')}{' '}
              {isGenerating
                ? t('process.statusGenerating', { sec: Math.max(1, Math.round(elapsedMs / 1000)) })
                : t('process.statusReady')}{' '}
              {t('process.activeInMode', {
                count: displayedChain.filter((m) => m.enabled !== false).length,
              })}
            </p>
          </div>
          <button
            type="button"
            onClick={onClose}
            aria-label={t('process.closeAria')}
            className="p-1.5 text-[#71717A] hover:text-[#18181B] dark:hover:text-white rounded-lg hover:bg-black/[0.05] dark:hover:bg-white/[0.07]"
          >
            <X className="w-4 h-4" aria-hidden="true" />
          </button>
        </div>

        <div className="flex-1 overflow-y-auto overscroll-contain p-5 space-y-5">
          {providers && (
            <div className="flex flex-wrap items-center gap-1.5 text-[11px]">
              <span className="text-[#71717A] dark:text-[#8E929B] mr-1">{t('process.apiKeys')}</span>
              {(['gemini', 'groq', 'openrouter'] as const).map((prov) => {
                const ok = Boolean(providers[prov]);
                const badge = providerBadgeStyle(prov);
                return (
                  <span
                    key={prov}
                    className={`px-2 py-0.5 rounded-full font-medium ${
                      ok
                        ? badge.cls
                        : 'bg-black/[0.05] text-[#A1A1AA] dark:bg-white/[0.06] dark:text-[#6B7280] line-through'
                    }`}
                  >
                    {badge.label}
                  </span>
                );
              })}
            </div>
          )}

          {isGenerating && (
            <div className="p-4 rounded-xl bg-white dark:bg-[#202227] border border-[#2563EB]/30 dark:border-[#8AB4F8]/30 flex items-center justify-between gap-3">
              <div className="space-y-0.5 min-w-0">
                <div className="text-xs font-semibold text-[#18181B] dark:text-[#F1F3F4]">
                  {t('process.activeGeneration', { mode: t(`process.tab.${activeBrainMode}`) })}
                </div>
                <div className="text-[11px] text-[#71717A] dark:text-[#9AA0A6] truncate" title={activeModel}>
                  {t('process.modelLabel')}{' '}
                  <span className="font-medium text-[#18181B] dark:text-[#E8EAED]">
                    {formatModelDisplayName(activeModel, lang)}
                  </span>
                  {elapsedMs > 0 ? ` · ${t('common.sec', { n: Math.max(1, Math.round(elapsedMs / 1000)) })}` : ''}
                </div>
              </div>
              <button
                type="button"
                onClick={onCancelGeneration}
                className="inline-flex items-center gap-1.5 px-3 py-1.5 text-xs font-medium text-red-600 dark:text-red-400 bg-red-500/10 hover:bg-red-500/20 rounded-lg transition-colors whitespace-nowrap"
              >
                <Square className="w-3 h-3 fill-current" aria-hidden="true" />
                <span>{t('common.cancel')}</span>
              </button>
            </div>
          )}

          <div className="space-y-3">
            {/* Вкладки режимів */}
            <div className="grid grid-cols-4 gap-1 p-1 rounded-xl bg-black/[0.04] dark:bg-white/[0.05]">
              {MODE_TABS.map((tab) => {
                const active = selectedMode === tab.id;
                const tabCustom = modeChains?.[tab.id]?.is_custom;
                return (
                  <button
                    key={tab.id}
                    type="button"
                    onClick={() => setSelectedMode(tab.id)}
                    className={`px-2 py-1.5 rounded-lg text-[11px] font-medium transition-colors flex items-center justify-center gap-1 ${
                      active
                        ? 'bg-white dark:bg-[#26282E] text-[#18181B] dark:text-[#F1F3F4] shadow-sm'
                        : 'text-[#71717A] dark:text-[#9AA0A6] hover:text-[#18181B] dark:hover:text-white'
                    }`}
                  >
                    <span>{t(tab.labelKey)}</span>
                    {tabCustom && (
                      <span className="w-1.5 h-1.5 rounded-full bg-[#2563EB] dark:bg-[#8AB4F8]" />
                    )}
                  </button>
                );
              })}
            </div>

            <div className="flex items-center justify-between gap-2">
              <div className="min-w-0">
                <div className="flex items-center gap-2">
                  <h3 className="text-xs font-medium text-[#18181B] dark:text-[#E8EAED]">
                    {t('process.chainLabel', { mode: t(activeTabMeta.labelKey) })}
                  </h3>
                  {currentModeIsCustom && (
                    <span className="px-1.5 py-0.5 text-[10px] font-medium rounded bg-[#2563EB]/10 text-[#2563EB] dark:bg-[#8AB4F8]/15 dark:text-[#8AB4F8]">
                      {t('process.customSet')}
                    </span>
                  )}
                </div>
                <p className="text-[11px] text-[#71717A] dark:text-[#8E929B]">
                  {t(activeTabMeta.hintKey)}
                </p>
              </div>
              <div className="flex items-center gap-1.5 shrink-0">
                {currentModeIsCustom && onResetModelChain && (
                  <button
                    type="button"
                    disabled={savingChain}
                    onClick={() => onResetModelChain(selectedMode)}
                    title={t('process.resetTitle')}
                    className="inline-flex items-center gap-1 px-2 py-1 rounded-lg text-[11px] font-medium text-[#52525B] dark:text-[#9AA0A6] hover:bg-black/[0.05] dark:hover:bg-white/[0.08] disabled:opacity-50 transition-colors"
                  >
                    <RotateCcw className="w-3 h-3" aria-hidden="true" />
                    <span>{t('process.preset')}</span>
                  </button>
                )}
                {onUpdateModelChain && (
                  <button
                    type="button"
                    disabled={savingChain}
                    onClick={() => setPickerOpen((v) => !v)}
                    className="inline-flex items-center gap-1 px-2.5 py-1 rounded-lg text-[11px] font-medium bg-[#18181B] text-white dark:bg-[#8AB4F8] dark:text-[#131314] hover:opacity-90 disabled:opacity-50 transition-opacity"
                  >
                    <Plus className="w-3 h-3" aria-hidden="true" />
                    <span>{t('process.add')}</span>
                  </button>
                )}
              </div>
            </div>

            {pickerOpen && onUpdateModelChain && (
              <div className="p-3 rounded-xl bg-white dark:bg-[#1E2024] border border-black/[0.09] dark:border-white/[0.1] space-y-2.5">
                <div className="flex items-center justify-between gap-2">
                  <span className="text-[11px] font-semibold text-[#18181B] dark:text-[#E8EAED]">
                    {t('process.availableFreeModels', { count: filteredCatalog.length })}
                  </span>
                  <div className="flex items-center gap-1">
                    {onRefreshAvailableModels && (
                      <button
                        type="button"
                        disabled={loadingAvailableModels}
                        onClick={() => onRefreshAvailableModels(true)}
                        className="inline-flex items-center gap-1 px-2 py-0.5 rounded text-[10.5px] text-[#52525B] dark:text-[#9AA0A6] hover:bg-black/[0.05] dark:hover:bg-white/[0.08] disabled:opacity-50"
                      >
                        <RefreshCw className={`w-3 h-3 ${loadingAvailableModels ? 'animate-spin' : ''}`} />
                        <span>{t('process.refreshFromApi')}</span>
                      </button>
                    )}
                    <button
                      type="button"
                      onClick={() => setPickerOpen(false)}
                      className="p-0.5 text-[#71717A] hover:text-[#18181B] dark:hover:text-white"
                    >
                      <X className="w-3.5 h-3.5" />
                    </button>
                  </div>
                </div>

                <div className="flex items-center gap-1.5">
                  <div className="relative flex-1">
                    <Search className="w-3 h-3 absolute left-2.5 top-1/2 -translate-y-1/2 text-[#A1A1AA]" />
                    <input
                      type="text"
                      value={pickerSearch}
                      onChange={(e) => setPickerSearch(e.target.value)}
                      placeholder={t('process.searchModel')}
                      className="w-full pl-7 pr-2.5 py-1 text-xs rounded-lg bg-black/[0.04] dark:bg-white/[0.06] text-[#18181B] dark:text-[#F1F3F4] placeholder-[#A1A1AA] focus:outline-none focus:ring-1 focus:ring-[#2563EB]/40"
                    />
                  </div>
                </div>

                <div className="flex items-center gap-1">
                  {(['all', 'gemini', 'groq', 'openrouter'] as const).map((prov) => (
                    <button
                      key={prov}
                      type="button"
                      onClick={() => setPickerProvider(prov)}
                      className={`px-2 py-0.5 rounded-md text-[10.5px] font-medium transition-colors ${
                        pickerProvider === prov
                          ? 'bg-[#18181B] text-white dark:bg-[#8AB4F8] dark:text-[#131314]'
                          : 'bg-black/[0.04] dark:bg-white/[0.06] text-[#71717A] dark:text-[#9AA0A6]'
                      }`}
                    >
                      {prov === 'all' ? t('process.allProviders') : providerBadgeStyle(prov).label}
                    </button>
                  ))}
                </div>

                <div className="max-h-48 overflow-y-auto divide-y divide-black/[0.05] dark:divide-white/[0.05] rounded-lg border border-black/[0.06] dark:border-white/[0.06]">
                  {filteredCatalog.length === 0 ? (
                    <div className="p-3 text-center text-[11px] text-[#71717A] dark:text-[#8E929B]">
                      {loadingAvailableModels
                        ? t('process.loadingModels')
                        : t('process.noModelsForFilter')}
                    </div>
                  ) : (
                    filteredCatalog.map((spec) => {
                      const badge = providerBadgeStyle(spec.provider);
                      const specQuota = formatQuotaReset(spec.quota_status, nowMs, lang);
                      return (
                        <button
                          key={spec.id}
                          type="button"
                          disabled={savingChain}
                          onClick={() => handleAddModel(spec)}
                          className="w-full px-2.5 py-2 flex items-center justify-between gap-2 text-left hover:bg-black/[0.03] dark:hover:bg-white/[0.05] transition-colors disabled:opacity-50"
                        >
                          <div className="min-w-0">
                            <div
                              className="text-xs font-medium text-[#18181B] dark:text-[#E8EAED] truncate"
                              title={spec.id}
                            >
                              {formatModelDisplayName(spec.id, lang)}
                            </div>
                            <div className="flex items-center gap-1.5 mt-0.5 flex-wrap">
                              <span className={`px-1.5 py-0.2 rounded text-[9.5px] font-medium ${badge.cls}`}>
                                {badge.label}
                              </span>
                              <span
                                className={`px-1.5 py-0.2 rounded text-[9.5px] font-medium ${
                                  spec.tier === 'smart'
                                    ? 'bg-emerald-500/12 text-emerald-700 dark:bg-emerald-400/15 dark:text-emerald-300'
                                    : 'bg-black/[0.06] text-[#52525B] dark:bg-white/[0.08] dark:text-[#9AA0A6]'
                                }`}
                              >
                                {spec.tier === 'smart' ? 'Smart' : 'Fast'}
                              </span>
                              <span className="text-[10px] text-[#71717A] dark:text-[#8E929B] truncate">
                                {formatModelCapabilities(
                                  {
                                    supportsPdf: spec.supports_pdf,
                                    supportsVision: spec.supports_vision,
                                  },
                                  lang
                                )}
                              </span>
                              {specQuota && (
                                <span
                                  className="px-1.5 py-0.2 rounded text-[9.5px] font-medium bg-amber-500/15 text-amber-700 dark:bg-amber-400/15 dark:text-amber-300"
                                  title={specQuota.fullTitle}
                                >
                                  {t('process.quota.shortBadge', { time: specQuota.shortCountdown })}
                                </span>
                              )}
                            </div>
                          </div>
                          <Plus className="w-3.5 h-3.5 text-[#2563EB] dark:text-[#8AB4F8] shrink-0" />
                        </button>
                      );
                    })
                  )}
                </div>
              </div>
            )}

            <div className="divide-y divide-black/[0.06] dark:divide-white/[0.06] rounded-xl bg-white dark:bg-[#1E2024] border border-black/[0.07] dark:border-white/[0.07] overflow-hidden">
              {displayedChain.map((model, idx) => {
                const isEnabled = model.enabled !== false;
                const enabledCount = displayedChain.filter((m) => m.enabled !== false).length;
                const disableToggleOff = isEnabled && enabledCount <= 1;
                const disableRemove = displayedChain.length <= 1 || (isEnabled && enabledCount <= 1);
                const provBadge = providerBadgeStyle(model.provider || inferProvider(model.name));
                const quotaInfo = formatQuotaReset(model.quotaStatus, nowMs, lang);
                const isQuotaExhausted = Boolean(isEnabled && quotaInfo && model.state !== 'active');
                const showInlineReason =
                  Boolean(model.reason) && !(isQuotaExhausted && isQuotaModelReason(model.reason));
                return (
                  <div
                    key={model.name || model.id}
                    draggable={Boolean(onUpdateModelChain)}
                    onDragStart={() => setDragIndex(idx)}
                    onDragOver={(e) => {
                      if (onUpdateModelChain) e.preventDefault();
                    }}
                    onDrop={() => handleDropModel(idx)}
                    onDragEnd={() => setDragIndex(null)}
                    className={`px-3 py-2.5 flex items-center justify-between gap-2 text-xs transition-opacity ${
                      !isEnabled ? 'opacity-55' : ''
                    } ${isQuotaExhausted ? 'bg-amber-500/[0.04] dark:bg-amber-400/[0.05]' : ''} ${
                      dragIndex === idx ? 'bg-black/[0.03] dark:bg-white/[0.04]' : ''
                    }`}
                  >
                    <div className="flex items-center gap-2 min-w-0 flex-1">
                      {onUpdateModelChain && (
                        <span
                          className="cursor-grab active:cursor-grabbing text-[#A1A1AA] dark:text-[#6B7280] shrink-0"
                          title={t('process.dragToReorder')}
                        >
                          <GripVertical className="w-3.5 h-3.5" aria-hidden="true" />
                        </span>
                      )}
                      <span className="font-mono text-[10.5px] text-[#71717A] dark:text-[#8E929B] tabular-nums shrink-0">
                        #{idx + 1}
                      </span>
                      <div className="min-w-0 flex-1">
                        <div
                          className="text-xs font-medium text-[#18181B] dark:text-[#E8EAED] truncate"
                          title={model.name}
                        >
                          {formatModelDisplayName(model.name, lang)}
                        </div>
                        <div className="flex items-center gap-1 mt-0.5 flex-wrap">
                          <span className={`px-1.5 py-0.2 rounded text-[9.5px] font-medium ${provBadge.cls}`}>
                            {provBadge.label}
                          </span>
                          {model.modelTier && (
                            <span
                              className={`px-1.5 py-0.2 rounded text-[9.5px] font-medium ${
                                model.modelTier === 'smart'
                                  ? 'bg-emerald-500/12 text-emerald-700 dark:bg-emerald-400/15 dark:text-emerald-300'
                                  : 'bg-black/[0.06] text-[#52525B] dark:bg-white/[0.08] dark:text-[#9AA0A6]'
                              }`}
                            >
                              {model.modelTier === 'smart' ? 'Smart' : 'Fast'}
                            </span>
                          )}
                          {showInlineReason ? (
                            <span className="text-[10px] text-[#71717A] dark:text-[#8E929B] truncate">
                              · {localizeModelReason(model.reason, lang)}
                            </span>
                          ) : idx === 0 && !isQuotaExhausted ? (
                            <span className="text-[10px] text-[#71717A] dark:text-[#8E929B]">
                              · {t('process.primary')}
                            </span>
                          ) : null}
                        </div>
                        {quotaInfo && (
                          <div
                            className="mt-1 inline-flex items-center gap-1 text-[10.5px] text-amber-700 dark:text-amber-300 tabular-nums"
                            title={quotaInfo.fullTitle}
                          >
                            <Clock className="w-3 h-3 shrink-0" aria-hidden="true" />
                            <span>{quotaInfo.label}</span>
                          </div>
                        )}
                      </div>
                    </div>

                    <div className="flex items-center gap-1.5 shrink-0">
                      <div className="text-right">
                        <div
                          className={`text-[10.5px] font-medium ${
                            !isEnabled
                              ? 'text-[#71717A] dark:text-[#8E929B]'
                              : model.state === 'active'
                                ? 'text-[#2563EB] dark:text-[#8AB4F8]'
                                : isQuotaExhausted
                                  ? 'text-amber-600 dark:text-amber-400'
                                  : model.state === 'success'
                                    ? 'text-emerald-600 dark:text-emerald-400'
                                    : model.state === 'failed'
                                      ? 'text-red-600 dark:text-red-400'
                                      : model.state === 'skipped'
                                        ? 'text-amber-600 dark:text-amber-400'
                                        : 'text-[#71717A] dark:text-[#8E929B]'
                          }`}
                        >
                          {!isEnabled
                            ? t('process.state.disabled')
                            : model.state === 'active'
                              ? t('process.state.active')
                              : isQuotaExhausted
                                ? t('process.state.quotaExhausted')
                                : model.state === 'success'
                                  ? t('process.state.success')
                                  : model.state === 'failed'
                                    ? t('process.state.failed')
                                    : model.state === 'skipped'
                                      ? t('process.state.skipped')
                                      : t('process.state.ready')}
                        </div>
                        {isGenerating && model.state === 'active' && ((model.elapsedMs ?? 0) > 0 || elapsedMs > 0) ? (
                          (() => {
                            const totalSec = Math.max(1, Math.round(elapsedMs / 1000));
                            const modelSec =
                              (model.elapsedMs ?? 0) > 0
                                ? Math.max(1, Math.round((model.elapsedMs ?? 0) / 1000))
                                : totalSec;
                            const isAttemptReset =
                              elapsedMs > 0 && (model.elapsedMs ?? 0) > 0 && totalSec - modelSec >= 2;
                            return (
                              <div className="font-mono text-[10.5px] text-[#2563EB] dark:text-[#8AB4F8] tabular-nums">
                                {isAttemptReset
                                  ? t('process.attemptSec', { sec: modelSec })
                                  : t('common.sec', { n: modelSec })}
                              </div>
                            );
                          })()
                        ) : model.latencyMs ? (
                          <div className="font-mono text-[10.5px] text-[#71717A] tabular-nums">
                            {t('common.ms', { n: model.latencyMs })}
                          </div>
                        ) : null}
                      </div>

                      {onUpdateModelChain && (
                        <div className="flex items-center gap-0.5 pl-1 border-l border-black/[0.06] dark:border-white/[0.06]">
                          <button
                            type="button"
                            disabled={savingChain || idx === 0}
                            onClick={() => handleMoveModel(idx, -1)}
                            aria-label={t('process.moveUpAria', { name: model.name })}
                            className="p-1 rounded text-[#71717A] hover:text-[#18181B] dark:hover:text-white hover:bg-black/[0.05] dark:hover:bg-white/[0.08] disabled:opacity-25 disabled:pointer-events-none"
                          >
                            <ArrowUp className="w-3 h-3" aria-hidden="true" />
                          </button>
                          <button
                            type="button"
                            disabled={savingChain || idx === displayedChain.length - 1}
                            onClick={() => handleMoveModel(idx, 1)}
                            aria-label={t('process.moveDownAria', { name: model.name })}
                            className="p-1 rounded text-[#71717A] hover:text-[#18181B] dark:hover:text-white hover:bg-black/[0.05] dark:hover:bg-white/[0.08] disabled:opacity-25 disabled:pointer-events-none"
                          >
                            <ArrowDown className="w-3 h-3" aria-hidden="true" />
                          </button>
                          <button
                            type="button"
                            role="switch"
                            aria-checked={isEnabled}
                            aria-label={t('process.toggleAria', { name: model.name })}
                            disabled={savingChain || disableToggleOff}
                            onClick={() => handleToggleModel(idx)}
                            className={`ml-0.5 relative inline-flex h-4 w-7 shrink-0 items-center rounded-full transition-colors disabled:opacity-40 ${
                              isEnabled
                                ? 'bg-[#18181B] dark:bg-[#8AB4F8]'
                                : 'bg-black/[0.15] dark:bg-white/[0.18]'
                            }`}
                          >
                            <span
                              className={`inline-block h-3 w-3 transform rounded-full bg-white dark:bg-[#131314] transition-transform ${
                                isEnabled ? 'translate-x-3.5' : 'translate-x-0.5'
                              }`}
                            />
                          </button>
                          <button
                            type="button"
                            disabled={savingChain || disableRemove}
                            onClick={() => handleRemoveModel(idx)}
                            aria-label={t('process.removeAria', { name: model.name })}
                            title={t('process.removeTitle')}
                            className="p-1 rounded text-[#A1A1AA] hover:text-red-500 hover:bg-red-500/10 disabled:opacity-25 disabled:pointer-events-none"
                          >
                            <X className="w-3 h-3" aria-hidden="true" />
                          </button>
                        </div>
                      )}
                    </div>
                  </div>
                );
              })}
            </div>

            {/* Спадне віконце-шпаргалка для новачків */}
            <div className="rounded-xl bg-white dark:bg-[#1E2024] border border-black/[0.07] dark:border-white/[0.07] overflow-hidden">
              <button
                type="button"
                onClick={() => setGuideOpen((v) => !v)}
                aria-expanded={guideOpen}
                className="w-full px-3.5 py-2.5 flex items-center justify-between gap-2 text-left hover:bg-black/[0.02] dark:hover:bg-white/[0.03] transition-colors"
              >
                <span className="inline-flex items-center gap-2 text-xs font-medium text-[#18181B] dark:text-[#E8EAED]">
                  <HelpCircle className="w-3.5 h-3.5 text-[#2563EB] dark:text-[#8AB4F8] shrink-0" aria-hidden="true" />
                  <span>{t('process.guideTitle')}</span>
                </span>
                <ChevronDown
                  className={`w-3.5 h-3.5 text-[#71717A] transition-transform duration-200 shrink-0 ${
                    guideOpen ? 'rotate-180' : ''
                  }`}
                  aria-hidden="true"
                />
              </button>

              {guideOpen && (
                <div className="px-3.5 pb-3.5 pt-1 space-y-3 border-t border-black/[0.06] dark:border-white/[0.06] text-[11px] leading-relaxed">
                  <div className="overflow-hidden rounded-lg border border-black/[0.06] dark:border-white/[0.06]">
                    <table className="w-full text-left border-collapse">
                      <thead>
                        <tr className="bg-black/[0.03] dark:bg-white/[0.04] text-[10px] uppercase tracking-wide text-[#71717A] dark:text-[#8E929B]">
                          <th className="px-2.5 py-1.5 font-medium">{t('process.guide.colType')}</th>
                          <th className="px-2 py-1.5 font-medium">{t('process.guide.colSmart')}</th>
                          <th className="px-2 py-1.5 font-medium">{t('process.guide.colSpeed')}</th>
                          <th className="px-2.5 py-1.5 font-medium">{t('process.guide.colBestFor')}</th>
                        </tr>
                      </thead>
                      <tbody className="divide-y divide-black/[0.05] dark:divide-white/[0.05] text-[#18181B] dark:text-[#E8EAED]">
                        <tr>
                          <td className="px-2.5 py-2 align-top whitespace-nowrap">
                            <span className="px-1.5 py-0.5 rounded text-[10px] font-medium bg-emerald-500/12 text-emerald-700 dark:bg-emerald-400/15 dark:text-emerald-300">
                              Smart
                            </span>
                          </td>
                          <td className="px-2 py-2 align-top whitespace-nowrap text-amber-500">★★★★★</td>
                          <td className="px-2 py-2 align-top text-[#52525B] dark:text-[#9AA0A6]">
                            {t('process.guide.speedMedium')}
                          </td>
                          <td className="px-2.5 py-2 align-top text-[#52525B] dark:text-[#B0B5BE]">
                            {t('process.guide.smartBestFor')}
                          </td>
                        </tr>
                        <tr>
                          <td className="px-2.5 py-2 align-top whitespace-nowrap">
                            <span className="px-1.5 py-0.5 rounded text-[10px] font-medium bg-black/[0.06] text-[#52525B] dark:bg-white/[0.08] dark:text-[#9AA0A6]">
                              Fast
                            </span>
                          </td>
                          <td className="px-2 py-2 align-top whitespace-nowrap text-amber-500">★★★☆☆</td>
                          <td className="px-2 py-2 align-top text-[#52525B] dark:text-[#9AA0A6]">
                            {t('process.guide.speedInstant')}
                          </td>
                          <td className="px-2.5 py-2 align-top text-[#52525B] dark:text-[#B0B5BE]">
                            {t('process.guide.fastBestFor')}
                          </td>
                        </tr>
                      </tbody>
                    </table>
                  </div>

                  <div className="space-y-1.5">
                    <div className="text-[10.5px] font-medium text-[#71717A] dark:text-[#8E929B]">
                      {t('process.guide.badgesTitle')}
                    </div>
                    <div className="space-y-1 text-[#52525B] dark:text-[#B0B5BE]">
                      <div className="flex items-start gap-2">
                        <span className="px-1.5 py-0.2 rounded text-[9.5px] font-medium shrink-0 mt-0.5 bg-blue-500/12 text-blue-700 dark:bg-blue-400/15 dark:text-blue-300">
                          Gemini
                        </span>
                        <span>
                          <strong className="text-[#18181B] dark:text-[#E8EAED]">{t('process.guide.geminiTitle')}</strong>{' '}
                          {t('process.guide.geminiDescBefore')} <strong>{t('process.guide.geminiDescPdf')}</strong>{' '}
                          {t('process.guide.geminiDescAnd')} <strong>{t('process.guide.geminiDescPhoto')}</strong>{' '}
                          {t('process.guide.geminiDescAfter')}
                        </span>
                      </div>
                      <div className="flex items-start gap-2">
                        <span className="px-1.5 py-0.2 rounded text-[9.5px] font-medium shrink-0 mt-0.5 bg-orange-500/12 text-orange-700 dark:bg-orange-400/15 dark:text-orange-300">
                          Groq
                        </span>
                        <span>
                          <strong className="text-[#18181B] dark:text-[#E8EAED]">{t('process.guide.groqTitle')}</strong>{' '}
                          {t('process.guide.groqDesc')}
                        </span>
                      </div>
                      <div className="flex items-start gap-2">
                        <span className="px-1.5 py-0.2 rounded text-[9.5px] font-medium shrink-0 mt-0.5 bg-violet-500/12 text-violet-700 dark:bg-violet-400/15 dark:text-violet-300">
                          OpenRouter
                        </span>
                        <span>
                          <strong className="text-[#18181B] dark:text-[#E8EAED]">{t('process.guide.openrouterTitle')}</strong>{' '}
                          {t('process.guide.openrouterDesc')}
                        </span>
                      </div>
                    </div>
                  </div>

                  <div className="p-2.5 rounded-lg bg-[#2563EB]/[0.06] dark:bg-[#8AB4F8]/[0.08] text-[#18181B] dark:text-[#E8EAED]">
                    <strong>{t('process.guide.tipLabel')}</strong> {t('process.guide.tipBody')}
                  </div>
                </div>
              )}
            </div>
          </div>

          <div className="space-y-2.5">
            <h3 className="text-xs font-medium text-[#71717A] dark:text-[#8E929B]">
              {t('process.eventLog')}
            </h3>
            <div className="space-y-2">
              {events.map((ev) => (
                <div
                  key={ev.id}
                  className="flex items-baseline gap-3 text-xs leading-relaxed py-1.5 border-b border-black/[0.05] dark:border-white/[0.05] last:border-b-0"
                >
                  <span className="font-mono text-[11px] text-[#71717A] dark:text-[#7B808A] tabular-nums shrink-0">
                    {ev.time}
                  </span>
                  <span
                    className={
                      ev.level === 'success'
                        ? 'text-[#18181B] dark:text-[#E8EAED]'
                        : ev.level === 'warn'
                          ? 'text-amber-700 dark:text-amber-300'
                          : 'text-[#52525B] dark:text-[#9AA0A6]'
                    }
                  >
                    {localizeProcessEvent(ev.message, lang)}
                  </span>
                </div>
              ))}
            </div>
          </div>
        </div>
      </aside>
    </div>
  );
}
