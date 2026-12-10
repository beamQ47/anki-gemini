import { Component, type ErrorInfo, type ReactNode } from 'react';
import { translate } from '../lib/i18n';

interface ErrorBoundaryProps {
  children: ReactNode;
}

interface ErrorBoundaryState {
  hasError: boolean;
}

export class ErrorBoundary extends Component<ErrorBoundaryProps, ErrorBoundaryState> {
  state: ErrorBoundaryState = { hasError: false };

  static getDerivedStateFromError(): ErrorBoundaryState {
    return { hasError: true };
  }

  componentDidCatch(error: Error, info: ErrorInfo): void {
    console.error('Unhandled UI error:', error, info);
  }

  render() {
    if (this.state.hasError) {
      return (
        <div className="min-h-[100dvh] w-full flex items-center justify-center bg-[#F9F9F7] dark:bg-[#131314] text-[#18181B] dark:text-[#E8EAED] p-6">
          <div className="w-full max-w-md rounded-2xl bg-white dark:bg-[#191A1D] border border-black/[0.08] dark:border-white/[0.08] p-6 text-center space-y-4 shadow-lg">
            <h1 className="text-base font-semibold">
              {translate('error.boundaryTitle')}
            </h1>
            <p className="text-xs leading-relaxed text-[#71717A] dark:text-[#9AA0A6]">
              {translate('error.boundaryDesc')}
            </p>
            <button
              type="button"
              onClick={() => window.location.reload()}
              className="inline-flex items-center justify-center px-4 py-2 text-xs font-semibold text-white bg-[#18181B] dark:bg-[#E8EAED] dark:text-[#131314] hover:bg-[#2563EB] dark:hover:bg-white rounded-xl transition-colors"
            >
              {translate('error.boundaryReload')}
            </button>
          </div>
        </div>
      );
    }

    return this.props.children;
  }
}
