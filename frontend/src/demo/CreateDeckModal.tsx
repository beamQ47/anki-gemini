import { useEffect, useMemo, useRef, useState } from 'react';
import { FolderPlus, X } from 'lucide-react';
import type { DeckNode } from './types';
import { useI18n } from '../lib/i18n';

interface CreateDeckModalProps {
  open: boolean;
  initialParentId: string | null;
  decks: DeckNode[];
  onClose: () => void;
  onCreate: (title: string, parentId: string | null) => Promise<void>;
}

const naturalSort = (a: DeckNode, b: DeckNode) =>
  a.title.localeCompare(b.title, 'uk', { numeric: true, sensitivity: 'base' });

export function CreateDeckModal({
  open,
  initialParentId,
  decks,
  onClose,
  onCreate,
}: CreateDeckModalProps) {
  const { t } = useI18n();
  const [title, setTitle] = useState('');
  const [parentId, setParentId] = useState<string>(initialParentId ?? '');
  const [error, setError] = useState<string | null>(null);
  const [submitting, setSubmitting] = useState(false);
  const inputRef = useRef<HTMLInputElement | null>(null);

  useEffect(() => {
    if (!open) return;
    setTitle('');
    setParentId(initialParentId ?? '');
    setError(null);
    setSubmitting(false);
    const frame = window.requestAnimationFrame(() => {
      inputRef.current?.focus();
    });
    return () => window.cancelAnimationFrame(frame);
  }, [open, initialParentId]);

  useEffect(() => {
    if (!open || submitting) return;
    const handleKeyDown = (e: KeyboardEvent) => {
      if (e.key === 'Escape') {
        onClose();
      }
    };
    window.addEventListener('keydown', handleKeyDown);
    return () => window.removeEventListener('keydown', handleKeyDown);
  }, [open, submitting, onClose]);

  const sortedDecks = useMemo(() => [...decks].sort(naturalSort), [decks]);

  if (!open) return null;

  const trimmed = title.trim();
  const resolvedParentId = parentId || null;
  const parentDeck = resolvedParentId
    ? decks.find((d) => d.id === resolvedParentId)
    : undefined;

  const isDuplicate =
    trimmed.length > 0 &&
    decks.some(
      (d) =>
        (d.parentId ?? null) === resolvedParentId &&
        d.title.trim().toLowerCase() === trimmed.toLowerCase()
    );

  const errorMessage = isDuplicate ? t('createDeck.duplicateError') : error;

  const handleSubmit = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!trimmed || isDuplicate || submitting) return;
    setSubmitting(true);
    setError(null);
    try {
      await onCreate(trimmed, resolvedParentId);
      onClose();
    } catch (err) {
      setError(err instanceof Error ? err.message : t('toast.deckCreateFailed'));
    } finally {
      setSubmitting(false);
    }
  };

  return (
    <div
      className="fixed inset-0 z-[80] flex items-center justify-center p-4 bg-black/55 backdrop-blur-xs"
      onClick={() => {
        if (!submitting) onClose();
      }}
    >
      <div
        role="dialog"
        aria-modal="true"
        onClick={(e) => e.stopPropagation()}
        className="w-full max-w-md bg-[#F9F9F7] dark:bg-[#191A1D] border border-black/[0.08] dark:border-white/[0.08] rounded-2xl shadow-2xl overflow-hidden"
      >
        <div className="px-5 py-4 border-b border-black/[0.07] dark:border-white/[0.07] flex items-start justify-between gap-3">
          <div className="flex items-start gap-3 min-w-0">
            <div className="w-9 h-9 rounded-xl bg-[#2563EB]/10 dark:bg-[#8AB4F8]/15 text-[#2563EB] dark:text-[#8AB4F8] flex items-center justify-center shrink-0 mt-0.5">
              <FolderPlus className="w-4 h-4" aria-hidden="true" />
            </div>
            <div className="space-y-0.5 min-w-0">
              <h2 className="text-sm font-semibold text-[#18181B] dark:text-[#F1F3F4]">
                {resolvedParentId ? t('createDeck.subdeckTitle') : t('createDeck.title')}
              </h2>
              <p className="text-xs text-[#71717A] dark:text-[#9AA0A6] truncate">
                {parentDeck
                  ? t('createDeck.insideParent', { parent: parentDeck.title })
                  : t('createDeck.subtitle')}
              </p>
            </div>
          </div>

          <button
            type="button"
            disabled={submitting}
            onClick={onClose}
            aria-label={t('common.close')}
            className="p-1 text-[#71717A] hover:text-[#18181B] dark:hover:text-white rounded-lg disabled:opacity-40"
          >
            <X className="w-4 h-4" aria-hidden="true" />
          </button>
        </div>

        <form onSubmit={handleSubmit}>
          <div className="p-5 space-y-3.5">
            <div className="space-y-1.5">
              <label
                htmlFor="create-deck-name-input"
                className="block text-xs font-medium text-[#52525B] dark:text-[#9AA0A6]"
              >
                {t('createDeck.nameLabel')}
              </label>
              <input
                ref={inputRef}
                id="create-deck-name-input"
                type="text"
                autoFocus
                maxLength={120}
                value={title}
                disabled={submitting}
                onChange={(e) => {
                  setTitle(e.target.value);
                  if (error) setError(null);
                }}
                placeholder={t('saveDeck.newDeckNamePlaceholder')}
                className="w-full px-3 py-2 text-[16px] sm:text-sm bg-white dark:bg-[#202126] border border-black/[0.1] dark:border-white/[0.1] rounded-xl text-[#18181B] dark:text-[#F1F3F4] placeholder:text-[#71717A] dark:placeholder:text-[#7B808A] focus:outline-none focus:border-[#2563EB] dark:focus:border-[#8AB4F8]"
              />
            </div>

            {decks.length > 0 && (
              <div className="space-y-1.5">
                <label
                  htmlFor="create-deck-parent-select"
                  className="block text-xs font-medium text-[#52525B] dark:text-[#9AA0A6]"
                >
                  {t('saveDeck.parentLabel')}
                </label>
                <select
                  id="create-deck-parent-select"
                  value={parentId}
                  disabled={submitting}
                  onChange={(e) => {
                    setParentId(e.target.value);
                    if (error) setError(null);
                  }}
                  className="w-full px-3 py-2 text-xs bg-white dark:bg-[#202126] border border-black/[0.1] dark:border-white/[0.1] rounded-xl text-[#18181B] dark:text-[#F1F3F4] focus:outline-none focus:border-[#2563EB] dark:focus:border-[#8AB4F8]"
                >
                  <option value="">{t('saveDeck.rootOption')}</option>
                  {sortedDecks.map((d) => (
                    <option key={d.id} value={d.id}>
                      {d.title}
                    </option>
                  ))}
                </select>
              </div>
            )}

            {errorMessage && (
              <p className="text-xs text-red-600 dark:text-red-400">{errorMessage}</p>
            )}
          </div>

          <div className="px-5 py-3.5 border-t border-black/[0.07] dark:border-white/[0.07] flex items-center justify-end gap-2">
            <button
              type="button"
              disabled={submitting}
              onClick={onClose}
              className="px-3.5 py-2 text-xs font-medium text-[#52525B] dark:text-[#9AA0A6] hover:text-[#18181B] dark:hover:text-white rounded-xl transition-colors disabled:opacity-40"
            >
              {t('common.cancel')}
            </button>
            <button
              type="submit"
              disabled={!trimmed || isDuplicate || submitting}
              className="px-4 py-2 text-xs font-semibold rounded-xl transition-colors bg-[#18181B] dark:bg-[#E8EAED] text-white dark:text-[#131314] hover:bg-[#2563EB] dark:hover:bg-white disabled:opacity-40"
            >
              {submitting ? t('createDeck.creating') : t('createDeck.submit')}
            </button>
          </div>
        </form>
      </div>
    </div>
  );
}
