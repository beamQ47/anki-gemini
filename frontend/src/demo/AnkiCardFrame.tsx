import { useEffect, useMemo, useRef, useState } from 'react';
import DOMPurify from 'dompurify';
import {
  buildAnkiIframeSrcDoc,
  computeVirtualScale,
  extractKatexDocumentCss,
} from '../lib/anki';

interface AnkiCardFrameProps {
  html: string;
  css?: string;
  title?: string;
  className?: string;
  interactive?: boolean;
  nightMode?: boolean;
  virtualWidth?: number;
}

/**
 * Renders a single Anki card face inside an isolated `<iframe srcDoc>` so
 * document-level rules (`html`, `body`, `:root`, `.card`, `100vh`, `position: fixed`,
 * animations) match Anki Desktop 1:1 without leaking onto React UI labels.
 */
export function AnkiCardFrame({
  html,
  css = '',
  title = 'Anki card preview',
  className = 'w-full h-[240px]',
  interactive = true,
  nightMode = false,
  virtualWidth,
}: AnkiCardFrameProps) {
  const containerRef = useRef<HTMLDivElement | null>(null);
  const [boxSize, setBoxSize] = useState<{ width: number; height: number }>({
    width: 0,
    height: 0,
  });

  useEffect(() => {
    if (!virtualWidth || virtualWidth <= 0) return;
    const el = containerRef.current;
    if (!el) return;

    const update = () => {
      const rect = el.getBoundingClientRect();
      if (rect.width > 0 || rect.height > 0) {
        setBoxSize({ width: rect.width, height: rect.height });
      }
    };
    update();

    if (typeof ResizeObserver === 'undefined') return;
    const ro = new ResizeObserver(update);
    ro.observe(el);
    return () => ro.disconnect();
  }, [virtualWidth]);

  const srcDoc = useMemo(() => {
    const katexCss = extractKatexDocumentCss();
    const baseHref = typeof window !== 'undefined' ? `${window.location.origin}/` : '';
    const extraCss = interactive
      ? ''
      : 'html, body { overflow: hidden !important; } .card { padding: 14px 16px !important; }';
    const sanitizedBody = DOMPurify.sanitize(html, {
      USE_PROFILES: { html: true, svg: true, mathMl: true },
    });
    return buildAnkiIframeSrcDoc({
      bodyHtml: sanitizedBody,
      userCss: css,
      katexCss,
      baseHref,
      extraCss,
      nightMode,
    });
  }, [html, css, interactive, nightMode]);

  const scaleMetrics = useMemo(
    () => computeVirtualScale(boxSize.width, boxSize.height, virtualWidth),
    [boxSize.width, boxSize.height, virtualWidth]
  );

  if (virtualWidth && virtualWidth > 0) {
    return (
      <div ref={containerRef} className={`relative overflow-hidden ${className}`}>
        <iframe
          title={title}
          srcDoc={srcDoc}
          sandbox="allow-same-origin"
          tabIndex={interactive ? 0 : -1}
          style={
            scaleMetrics
              ? {
                  width: `${scaleMetrics.width}px`,
                  height: `${scaleMetrics.height}px`,
                  transform: `scale(${scaleMetrics.scale})`,
                  transformOrigin: 'top left',
                }
              : {
                  width: '100%',
                  height: '100%',
                }
          }
          className={`block border-0 bg-transparent ${
            interactive ? '' : 'pointer-events-none'
          }`}
        />
      </div>
    );
  }

  return (
    <iframe
      title={title}
      srcDoc={srcDoc}
      sandbox="allow-same-origin"
      tabIndex={interactive ? 0 : -1}
      className={`block border-0 bg-transparent ${
        interactive ? '' : 'pointer-events-none'
      } ${className}`}
    />
  );
}
