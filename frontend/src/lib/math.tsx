import React from 'react';
import katex from 'katex';

interface MathTextProps {
  text: string;
  className?: string;
}

const MATH_TOKEN_RE = /(\\\[[\s\S]*?\\\]|\\\([\s\S]*?\\\)|\$\$[\s\S]*?\$\$)/g;

/**
 * Renders plain text mixed with Anki/LaTeX delimiters (`\(...\)`, `\[...\]`, `$$...$$`)
 * via KaTeX without changing parent layout or typography.
 */
export function MathText({ text, className }: MathTextProps) {
  const source = String(text ?? '');
  if (!source) return null;

  const parts = source.split(MATH_TOKEN_RE);
  return (
    <span className={className}>
      {parts.map((part, idx) => {
        if (!part) return null;
        let tex: string | null = null;
        let displayMode = false;

        if (part.startsWith('\\[') && part.endsWith('\\]')) {
          tex = part.slice(2, -2).trim();
          displayMode = true;
        } else if (part.startsWith('$$') && part.endsWith('$$')) {
          tex = part.slice(2, -2).trim();
          displayMode = true;
        } else if (part.startsWith('\\(') && part.endsWith('\\)')) {
          tex = part.slice(2, -2).trim();
          displayMode = false;
        }

        if (tex === null) {
          return <React.Fragment key={idx}>{part}</React.Fragment>;
        }

        try {
          const html = katex.renderToString(tex, {
            displayMode,
            throwOnError: false,
            strict: false,
          });
          return (
            <span
              key={idx}
              className={displayMode ? 'block my-1.5 overflow-x-auto' : 'inline-block align-middle'}
              dangerouslySetInnerHTML={{ __html: html }}
            />
          );
        } catch {
          return <React.Fragment key={idx}>{part}</React.Fragment>;
        }
      })}
    </span>
  );
}
