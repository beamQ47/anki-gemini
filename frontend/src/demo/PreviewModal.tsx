import { useEffect, useMemo, useRef, useState } from 'react';
import DOMPurify from 'dompurify';
import { ChevronLeft, ChevronRight, Monitor, Moon, RotateCw, Smartphone, Sun, X } from 'lucide-react';
import { buildPreviewRender, resolveFieldNames } from '../lib/anki';
import { useI18n } from '../lib/i18n';
import type { CardTemplate, Flashcard } from './types';

interface PreviewModalProps {
  isDark?: boolean;
  cards: Flashcard[] | null;
  initialIndex?: number;
  modelCss?: string;
  fieldNames?: string[];
  templates?: CardTemplate[];
  frontHtml?: string;
  backHtml?: string;
  onClose: () => void;
}

export function PreviewModal({
  isDark = false,
  cards,
  initialIndex = 0,
  modelCss = '',
  fieldNames,
  templates,
  frontHtml = '',
  backHtml = '',
  onClose,
}: PreviewModalProps) {
  const { t } = useI18n();
  const [index, setIndex] = useState(initialIndex);
  const [flipped, setFlipped] = useState(false);
  const [ankiNightMode, setAnkiNightMode] = useState<boolean>(isDark);
  const [deviceMode, setDeviceMode] = useState<'desktop' | 'phone'>('desktop');
  const scrollRef = useRef<HTMLDivElement | null>(null);

  useEffect(() => {
    setAnkiNightMode(isDark);
  }, [isDark]);

  const resolvedFieldNames = useMemo(
    () => (cards && cards.length > 0 ? resolveFieldNames(cards, fieldNames) : []),
    [cards, fieldNames]
  );

  const activeCard = cards && cards.length > 0 ? (cards[index] ?? cards[0]) : null;
  const preview = useMemo(() => {
    if (!activeCard) {
      return { frontHtml: '', backHtml: '', scopedCss: '' };
    }
    const rendered = buildPreviewRender({
      card: activeCard,
      fieldNames: resolvedFieldNames,
      templates,
      userCss: modelCss,
      frontHtml,
      backHtml,
      scopeSelector: '#preview-anki-scope',
    });
    const sanitizeOpts = { USE_PROFILES: { html: true, svg: true, mathMl: true } };
    return {
      frontHtml: DOMPurify.sanitize(rendered.frontHtml, sanitizeOpts),
      backHtml: DOMPurify.sanitize(rendered.backHtml, sanitizeOpts),
      scopedCss: rendered.scopedCss,
    };
  }, [activeCard, resolvedFieldNames, templates, modelCss, frontHtml, backHtml]);

  useEffect(() => {
    setIndex(initialIndex);
    setFlipped(false);
  }, [cards, initialIndex]);

  useEffect(() => {
    if (scrollRef.current) {
      scrollRef.current.scrollTop = 0;
    }
  }, [flipped, index, cards]);

  useEffect(() => {
    if (!cards || cards.length === 0) return;
    const onKeyDown = (e: KeyboardEvent) => {
      if (e.key === 'Escape') {
        e.preventDefault();
        onClose();
        return;
      }
      const target = e.target;
      const isInteractive =
        target instanceof HTMLButtonElement ||
        target instanceof HTMLInputElement ||
        target instanceof HTMLTextAreaElement ||
        target instanceof HTMLAnchorElement;
      if ((e.key === ' ' || e.key === 'Enter') && !isInteractive) {
        e.preventDefault();
        setFlipped((v) => !v);
      }
      if (e.key === 'ArrowRight') {
        setIndex((i) => Math.min(cards.length - 1, i + 1));
        setFlipped(false);
      }
      if (e.key === 'ArrowLeft') {
        setIndex((i) => Math.max(0, i - 1));
        setFlipped(false);
      }
    };
    window.addEventListener('keydown', onKeyDown);
    return () => window.removeEventListener('keydown', onKeyDown);
  }, [cards, onClose]);

  if (!cards || cards.length === 0) return null;

  return (
    <div
      className="fixed inset-0 z-[70] flex items-center justify-center p-4 bg-black/55 backdrop-blur-xs"
      onClick={onClose}
    >
      <div
        role="dialog"
        aria-modal="true"
        aria-label={t('preview.title')}
        onClick={(e) => e.stopPropagation()}
        className="w-full max-w-2xl max-h-[90dvh] flex flex-col bg-[#F9F9F7] dark:bg-[#191A1D] border border-black/[0.08] dark:border-white/[0.08] rounded-2xl shadow-2xl overflow-hidden"
      >
        <div className="px-6 py-4 border-b border-black/[0.07] dark:border-white/[0.07] flex items-center justify-between gap-4 shrink-0 relative z-10 bg-[#F9F9F7] dark:bg-[#191A1D]">
          <div className="flex items-center gap-2 text-sm">
            <span className="font-semibold text-[#18181B] dark:text-[#F1F3F4]">
              {t('preview.title')}
            </span>
            <span className="text-[#71717A] dark:text-[#8E929B]" aria-hidden="true">
              ·
            </span>
            <span className="font-mono text-xs text-[#71717A] dark:text-[#8E929B] tabular-nums">
              {index + 1} / {cards.length}
            </span>
          </div>

          <div className="flex items-center gap-2">
            <div
              className="inline-flex items-center rounded-lg bg-black/[0.05] dark:bg-white/[0.06] p-0.5 text-[11px]"
              role="group"
              aria-label={t('preview.screenSizeAria')}
            >
              <button
                type="button"
                onClick={() => setDeviceMode('desktop')}
                className={`inline-flex items-center gap-1 px-2 py-1 rounded-md transition-colors ${
                  deviceMode === 'desktop'
                    ? 'bg-white dark:bg-[#2A2C32] text-[#18181B] dark:text-white font-medium shadow-xs'
                    : 'text-[#71717A] dark:text-[#9AA0A6]'
                }`}
              >
                <Monitor className="w-3 h-3" aria-hidden="true" />
                <span className="hidden sm:inline">{t('preview.desktop')}</span>
              </button>
              <button
                type="button"
                onClick={() => setDeviceMode('phone')}
                className={`inline-flex items-center gap-1 px-2 py-1 rounded-md transition-colors ${
                  deviceMode === 'phone'
                    ? 'bg-white dark:bg-[#2A2C32] text-[#18181B] dark:text-white font-medium shadow-xs'
                    : 'text-[#71717A] dark:text-[#9AA0A6]'
                }`}
              >
                <Smartphone className="w-3 h-3" aria-hidden="true" />
                <span className="hidden sm:inline">{t('preview.phone')}</span>
              </button>
            </div>

            <div
              className="inline-flex items-center rounded-lg bg-black/[0.05] dark:bg-white/[0.06] p-0.5 text-[11px]"
              role="group"
              aria-label={t('preview.ankiModeAria')}
            >
              <span className="px-1.5 text-[#71717A] dark:text-[#8E929B] font-medium hidden sm:inline">
                Anki:
              </span>
              <button
                type="button"
                onClick={() => setAnkiNightMode(false)}
                className={`inline-flex items-center gap-1 px-2 py-1 rounded-md transition-colors ${
                  !ankiNightMode
                    ? 'bg-white dark:bg-[#2A2C32] text-[#18181B] dark:text-white font-medium shadow-xs'
                    : 'text-[#71717A] dark:text-[#9AA0A6]'
                }`}
              >
                <Sun className="w-3 h-3" aria-hidden="true" />
                <span className="hidden sm:inline">{t('preview.day')}</span>
              </button>
              <button
                type="button"
                onClick={() => setAnkiNightMode(true)}
                className={`inline-flex items-center gap-1 px-2 py-1 rounded-md transition-colors ${
                  ankiNightMode
                    ? 'bg-white dark:bg-[#2A2C32] text-[#18181B] dark:text-white font-medium shadow-xs'
                    : 'text-[#71717A] dark:text-[#9AA0A6]'
                }`}
              >
                <Moon className="w-3 h-3" aria-hidden="true" />
                <span className="hidden sm:inline">{t('preview.night')}</span>
              </button>
            </div>

            <button
              type="button"
              onClick={onClose}
              aria-label={t('preview.closeAria')}
              className="p-1.5 text-[#71717A] hover:text-[#18181B] dark:hover:text-white rounded-lg hover:bg-black/[0.05] dark:hover:bg-white/[0.07] transition-colors"
            >
              <X className="w-4 h-4" aria-hidden="true" />
            </button>
          </div>
        </div>

        <div className="p-5 sm:p-6 flex-1 min-h-0 flex flex-col gap-2.5">
          <div className="flex items-center justify-between gap-3 text-xs shrink-0">
            <span
              className={
                flipped
                  ? 'font-medium text-[#2563EB] dark:text-[#8AB4F8]'
                  : 'text-[#71717A] dark:text-[#8E929B]'
              }
            >
              {flipped
                ? t('preview.backSide')
                : t('preview.frontSide', { field: resolvedFieldNames[0] || t('common.question') })}
            </span>
            <span className="text-[11px] text-[#A1A1AA] dark:text-[#6E737D] hidden sm:inline">
              {flipped ? t('preview.hintFlipped') : t('preview.hintFront')}
            </span>
          </div>

          <div
            id="preview-anki-scope"
            role="button"
            tabIndex={0}
            onClick={() => {
              if (!window.getSelection()?.toString()) {
                setFlipped((v) => !v);
              }
            }}
            style={{
              transform: 'translateZ(0)',
              contain: 'layout paint',
              isolation: 'isolate',
            }}
            className={`deck-preview-scope relative h-[min(520px,58dvh)] sm:h-[min(520px,62dvh)] mx-auto rounded-xl overflow-hidden border bg-white dark:bg-[#202126] transition-all focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-[#2563EB] ${
              deviceMode === 'phone' ? 'w-full max-w-[390px]' : 'w-full'
            } ${
              flipped
                ? 'border-[#2563EB]/35 dark:border-[#8AB4F8]/35'
                : 'border-black/[0.08] dark:border-white/[0.08]'
            }`}
          >
            {preview.scopedCss && <style>{preview.scopedCss}</style>}
            <div
              ref={scrollRef}
              className="relative w-full h-full flex-1 min-h-0 overflow-y-auto overflow-x-hidden"
            >
              <div className={`card relative min-h-full w-full${ankiNightMode ? ' nightMode' : ''}`}>
                <div
                  id="qa"
                  className="anki-fields-stack"
                  dangerouslySetInnerHTML={{
                    __html: flipped ? preview.backHtml : preview.frontHtml,
                  }}
                />
              </div>
            </div>
          </div>
        </div>

        <div className="px-6 py-4 border-t border-black/[0.07] dark:border-white/[0.07] flex items-center justify-between gap-4 shrink-0 relative z-10 bg-[#F9F9F7] dark:bg-[#191A1D]">
          <button
            type="button"
            disabled={index === 0}
            onClick={() => {
              setIndex((i) => Math.max(0, i - 1));
              setFlipped(false);
            }}
            className="inline-flex items-center gap-1.5 px-3.5 py-2 text-xs font-medium text-[#3F3F46] dark:text-[#D4D7DD] bg-white dark:bg-[#232428] border border-black/[0.08] dark:border-white/[0.08] rounded-xl disabled:opacity-35 hover:bg-black/[0.03] dark:hover:bg-white/[0.06] transition-colors"
          >
            <ChevronLeft className="w-4 h-4" aria-hidden="true" />
            <span>{t('common.back')}</span>
          </button>

          <button
            type="button"
            onClick={() => setFlipped((v) => !v)}
            className="inline-flex items-center gap-1.5 px-4 py-2 text-xs font-semibold text-white bg-[#18181B] dark:bg-[#E8EAED] dark:text-[#131314] hover:bg-[#2563EB] dark:hover:bg-white rounded-xl transition-colors"
          >
            <RotateCw className="w-3.5 h-3.5" aria-hidden="true" />
            <span>{flipped ? t('preview.showQuestion') : t('preview.flip')}</span>
          </button>

          <button
            type="button"
            disabled={index === cards.length - 1}
            onClick={() => {
              setIndex((i) => Math.min(cards.length - 1, i + 1));
              setFlipped(false);
            }}
            className="inline-flex items-center gap-1.5 px-3.5 py-2 text-xs font-medium text-[#3F3F46] dark:text-[#D4D7DD] bg-white dark:bg-[#232428] border border-black/[0.08] dark:border-white/[0.08] rounded-xl disabled:opacity-35 hover:bg-black/[0.03] dark:hover:bg-white/[0.06] transition-colors"
          >
            <span>{t('common.next')}</span>
            <ChevronRight className="w-4 h-4" aria-hidden="true" />
          </button>
        </div>
      </div>
    </div>
  );
}
