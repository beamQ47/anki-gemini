import {createRoot} from 'react-dom/client';
import 'katex/dist/katex.min.css';
import App from './App.tsx';
import {ErrorBoundary} from './demo/ErrorBoundary.tsx';
import {I18nProvider} from './lib/i18n';
import './index.css';

createRoot(document.getElementById('root')!).render(
  <I18nProvider>
    <ErrorBoundary>
      <App />
    </ErrorBoundary>
  </I18nProvider>
);
