import { AlertTriangle, X } from 'lucide-react';
import { useI18n } from '../lib/i18n';

interface ConfirmModalProps {
  open: boolean;
  title: string;
  description: string;
  confirmLabel?: string;
  danger?: boolean;
  onConfirm: () => void;
  onCancel: () => void;
}

export function ConfirmModal({
  open,
  title,
  description,
  confirmLabel,
  danger = true,
  onConfirm,
  onCancel,
}: ConfirmModalProps) {
  const { t } = useI18n();
  if (!open) return null;
  const resolvedConfirmLabel = confirmLabel ?? t('common.confirm');

  return (
    <div
      className="fixed inset-0 z-[80] flex items-center justify-center p-4 bg-black/55 backdrop-blur-xs"
      onClick={onCancel}
    >
      <div
        role="dialog"
        aria-modal="true"
        onClick={(e) => e.stopPropagation()}
        className="w-full max-w-md bg-[#F9F9F7] dark:bg-[#191A1D] border border-black/[0.08] dark:border-white/[0.08] rounded-2xl shadow-2xl overflow-hidden"
      >
        <div className="px-5 py-4 flex items-start justify-between gap-3">
          <div className="flex items-start gap-3">
            {danger && (
              <div className="w-9 h-9 rounded-xl bg-red-500/10 text-red-600 dark:text-red-400 flex items-center justify-center shrink-0 mt-0.5">
                <AlertTriangle className="w-4 h-4" aria-hidden="true" />
              </div>
            )}
            <div className="space-y-1">
              <h2 className="text-sm font-semibold text-[#18181B] dark:text-[#F1F3F4]">
                {title}
              </h2>
              <p className="text-xs text-[#71717A] dark:text-[#9AA0A6] leading-relaxed">
                {description}
              </p>
            </div>
          </div>

          <button
            type="button"
            onClick={onCancel}
            aria-label={t('common.close')}
            className="p-1 text-[#71717A] hover:text-[#18181B] dark:hover:text-white rounded-lg"
          >
            <X className="w-4 h-4" aria-hidden="true" />
          </button>
        </div>

        <div className="px-5 py-3.5 border-t border-black/[0.07] dark:border-white/[0.07] flex items-center justify-end gap-2">
          <button
            type="button"
            onClick={onCancel}
            className="px-3.5 py-2 text-xs font-medium text-[#52525B] dark:text-[#9AA0A6] hover:text-[#18181B] dark:hover:text-white rounded-xl transition-colors"
          >
            {t('common.cancel')}
          </button>
          <button
            type="button"
            onClick={() => {
              onConfirm();
              onCancel();
            }}
            className={`px-4 py-2 text-xs font-semibold rounded-xl transition-colors ${
              danger
                ? 'bg-red-600 hover:bg-red-700 text-white'
                : 'bg-[#18181B] dark:bg-[#E8EAED] text-white dark:text-[#131314] hover:bg-[#2563EB] dark:hover:bg-white'
            }`}
          >
            {resolvedConfirmLabel}
          </button>
        </div>
      </div>
    </div>
  );
}
