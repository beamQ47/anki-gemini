import katex from 'katex';
import type { CardTemplate, Flashcard } from '../demo/types';
import { formatCount, getCurrentLang, translate, type Language } from './i18n';

export const DEFAULT_FIELD_NAMES = ['Питання', 'Відповідь'];
const STRUCTURAL_KEYS = new Set(['id', 'createdAt', 'position', 'values', 'parentId']);

const EMPTY_FIELD_PLACEHOLDERS = new Set([
  '—', '–', '-', '―', '‒',
  'немає', 'нема', 'відсутнє', 'відсутня', 'відсутній',
  'н/д', 'n/d', 'n/a', 'na', 'null', 'none',
  'не застосовується', 'немає даних', 'без позначення',
  '.', '…', '...',
]);

export const FIELD_STYLES_CSS = `
.anki-field {
  margin: 0 0 12px;
  padding: 0 0 12px;
  border-bottom: 1px solid rgba(127, 127, 127, .25);
}
.anki-field:has(.label) {
  border-bottom: none;
}
.anki-field:last-child {
  margin-bottom: 0;
  padding-bottom: 0;
  border-bottom: none;
}
.anki-field-name {
  display: block;
  margin-bottom: 3px;
  font-size: 11px;
  font-weight: 700;
  line-height: 1.3;
  letter-spacing: .05em;
  text-transform: uppercase;
  opacity: .6;
}
.anki-field-value {
  display: block;
  font-size: 1em;
  line-height: 1.55;
  white-space: pre-wrap;
  overflow-wrap: anywhere;
}
`;

export const BASE_CARD_CSS = `
.card {
  font-family: system-ui, -apple-system, "Segoe UI", Roboto, sans-serif;
  font-size: 20px;
  line-height: 1.5;
  text-align: left;
  color: #1f2937;
  background: #ffffff;
  padding: 18px;
  margin: 0;
  box-sizing: border-box;
}
.anki-question {
  font-size: 1.1em;
  font-weight: 700;
  white-space: pre-wrap;
  overflow-wrap: anywhere;
}
#answer {
  margin: 16px 0 12px;
  border: none;
  border-top: 2px solid rgba(127, 127, 127, .3);
}
`;

export const DEFAULT_UNSTYLED_QA_CSS = `
#qa {
  max-width: 40em;
  margin: 0 auto;
}
`;

export function escapeHtml(value: unknown): string {
  return String(value ?? '').replace(/[&<>'"]/g, (c) => {
    switch (c) {
      case '&':
        return '&amp;';
      case '<':
        return '&lt;';
      case '>':
        return '&gt;';
      case "'":
        return '&#39;';
      case '"':
        return '&quot;';
      default:
        return c;
    }
  });
}

export function sanitizeFieldNames(names: unknown): string[] {
  if (!Array.isArray(names)) return [];
  const seen = new Set<string>();
  const out: string[] = [];
  for (const raw of names) {
    if (typeof raw !== 'string') continue;
    const name = raw.trim();
    if (!name || seen.has(name)) continue;
    seen.add(name);
    out.push(name);
  }
  return out;
}

export function resolveFieldNames(cards?: Flashcard[], explicit?: string[]): string[] {
  const explicitNames = sanitizeFieldNames(explicit);
  const seen = new Set<string>(explicitNames);
  const out = [...explicitNames];

  for (const card of cards || []) {
    if (!card) continue;
    for (const k of sanitizeFieldNames(card.fieldNames)) {
      if (!seen.has(k)) {
        seen.add(k);
        out.push(k);
      }
    }
    const values = card.values && typeof card.values === 'object' ? card.values : null;
    if (!values) continue;
    for (const key of Object.keys(values)) {
      if (STRUCTURAL_KEYS.has(key)) continue;
      const trimmed = key.trim();
      if (trimmed && !seen.has(trimmed)) {
        seen.add(trimmed);
        out.push(trimmed);
      }
    }
  }
  return out.length ? out : [...DEFAULT_FIELD_NAMES];
}

export function isFieldEmpty(value: unknown): boolean {
  if (value === null || value === undefined) return true;
  const raw = String(value)
    .replace(/<[^>]*>/g, '')
    .replace(/&nbsp;/g, ' ')
    .replace(/[\u200b-\u200d\ufeff\u00a0]/g, '')
    .trim();
  if (!raw) return true;
  return EMPTY_FIELD_PLACEHOLDERS.has(raw) || EMPTY_FIELD_PLACEHOLDERS.has(raw.toLowerCase());
}

const MATH_COMMANDS = new Set([
  'pi', 'alpha', 'beta', 'gamma', 'delta', 'epsilon', 'theta', 'lambda', 'mu',
  'nu', 'xi', 'rho', 'sigma', 'tau', 'phi', 'chi', 'psi', 'omega', 'infty',
  'partial', 'nabla', 'sum', 'prod', 'int', 'oint', 'lim', 'log', 'ln', 'lg',
  'exp', 'sin', 'cos', 'tan', 'cot', 'sec', 'csc', 'arcsin', 'arccos',
  'arctan', 'det', 'dim', 'deg', 'gcd', 'max', 'min', 'arg',
  'cdot', 'times', 'div', 'pm', 'mp', 'circ', 'leq', 'geq', 'neq', 'approx',
  'sim', 'simeq', 'cong', 'propto', 'equiv', 'in', 'subset', 'subseteq',
  'cup', 'cap', 'to', 'rightarrow', 'leftarrow', 'Rightarrow', 'mapsto',
  'ldots', 'cdots', 'qquad', 'quad', 'text', 'mathrm', 'mathbf',
  'mathbb', 'operatorname', 'displaystyle', 'begin', 'end', 'left', 'right',
  'pmatrix', 'bmatrix', 'vmatrix', 'matrix', 'cases', 'aligned', 'frac', 'sqrt',
]);
const MATH_COMMAND_RE = /\\([A-Za-z]+)(\{)?/g;
const MATH_POWER_RE = /(?<!\d\.)[A-Za-z0-9)\]]\s*[\^_]/g;
const MATH_EDGE_RE = /[A-Za-z0-9^(){}[\]\\=+\-./<>|'\s]/;
const MATH_MAX_LENGTH = 300;

export function normalizeMathDelimiters(value: unknown): string {
  const text = String(value == null ? '' : value);
  if (!text) return text;
  if (text.includes('\\(') || text.includes('\\[') || text.includes('$')) return text;

  const marks: Array<[number, number]> = [];
  MATH_COMMAND_RE.lastIndex = 0;
  for (let m = MATH_COMMAND_RE.exec(text); m; m = MATH_COMMAND_RE.exec(text)) {
    if (m[2] || MATH_COMMANDS.has(m[1].toLowerCase())) {
      marks.push([m.index, m.index + m[0].length]);
    }
  }
  MATH_POWER_RE.lastIndex = 0;
  for (let m = MATH_POWER_RE.exec(text); m; m = MATH_POWER_RE.exec(text)) {
    marks.push([m.index, m.index + m[0].length]);
  }
  if (!marks.length) return text;

  let start = Math.min(...marks.map((mark) => mark[0]));
  let end = Math.max(...marks.map((mark) => mark[1]));

  while (start > 0 && MATH_EDGE_RE.test(text[start - 1])) start--;
  while (end < text.length && MATH_EDGE_RE.test(text[end])) end++;

  while (start < end && ' \t:;,.'.includes(text[start])) {
    if (text[start] === '.' && /\d/.test(text[start + 1] || '')) break;
    start++;
  }
  while (end > start && ' \t:;,.'.includes(text[end - 1])) {
    if (text[end - 1] === '.' && /\d/.test(text[end] || '')) break;
    end--;
  }

  const span = text.slice(start, end);
  if (!span.trim() || span.length > MATH_MAX_LENGTH) return text;
  const [open, close] = span.includes('\n') ? ['\\[', '\\]'] : ['\\(', '\\)'];
  return text.slice(0, start) + open + span + close + text.slice(end);
}

export function cardEntries(card: Flashcard | null | undefined, fieldNames?: string[]): Array<[string, string]> {
  const values = card && card.values && typeof card.values === 'object' ? card.values : {};
  const explicit = sanitizeFieldNames(fieldNames);
  const names = explicit.length ? explicit : resolveFieldNames(card ? [card] : []);
  return names.map((name) => [name, String(values[name] ?? '')]);
}

export function canMergeCards(deckNames: string[], incomingNames: string[]): boolean {
  const target = sanitizeFieldNames(deckNames);
  const incoming = sanitizeFieldNames(incomingNames);
  if (!incoming.length) return true;
  return target.length === incoming.length && target.every((name, i) => name === incoming[i]);
}

function wrapStyleShell(shell: string | undefined, content: string): string {
  const s = String(shell || '').trim();
  if (s && s.includes('{{CONTENT}}')) {
    return s.replace('{{CONTENT}}', content);
  }
  return content;
}

export function buildCardTemplates(
  fieldNames: string[],
  frontHtml = '',
  backHtml = ''
): CardTemplate[] {
  const names = sanitizeFieldNames(fieldNames);
  if (!names.length) return [];
  const [head, ...tail] = names;
  const innerFront = `<div class="anki-question anki-field-1" data-field="${escapeHtml(head)}">{{${head}}}</div>`;
  const innerBack = tail
    .map(
      (name, idx) =>
        `{{#${name}}}` +
        `<div class="anki-field anki-field-${idx + 2}" data-field="${escapeHtml(name)}">` +
        `<div class="anki-field-name label">${escapeHtml(name)}</div>` +
        `<div class="anki-field-value content">{{${name}}}</div>` +
        `</div>` +
        `{{/${name}}}`
    )
    .join('');

  const qfmt = wrapStyleShell(frontHtml, innerFront);

  let effectiveBack = String(backHtml || '').trim();
  if (!effectiveBack && String(frontHtml || '').trim().includes('{{CONTENT}}')) {
    effectiveBack = String(frontHtml).trim();
  }

  let afmt: string;
  if (effectiveBack && (effectiveBack.includes('{{FRONT_SIDE}}') || effectiveBack.includes('{{BACK_CONTENT}}'))) {
    afmt = effectiveBack
      .replace('{{FRONT_SIDE}}', innerFront)
      .replace('{{BACK_CONTENT}}', innerBack);
  } else if (effectiveBack && effectiveBack.includes('{{CONTENT}}')) {
    const combined = tail.length ? `${innerFront}<hr id="answer">${innerBack}` : innerFront;
    afmt = effectiveBack.replace('{{CONTENT}}', combined);
  } else {
    afmt = tail.length ? `{{FrontSide}}<hr id="answer">${innerBack}` : `{{${head}}}`;
  }

  return [{ name: 'Картка 1', qfmt, afmt }];
}

function escapeRegExp(str: string): string {
  return str.replace(/[.*+?^${}()|[\]\\]/g, '\\$&');
}

/**
 * Renders an Anki Mustache template (`{{Field}}`, `{{#Field}}...{{/Field}}`,
 * `{{^Field}}...{{/Field}}`, `{{FrontSide}}`).
 */
export function renderAnkiTemplate(
  template: string,
  values: Record<string, string>,
  frontSideHtml = ''
): string {
  let out = String(template ?? '');
  if (!out) return '';

  // Handle conditional sections {{#Field}}...{{/Field}} and {{^Field}}...{{/Field}}
  // Iterate to resolve nested blocks cleanly.
  let changed = true;
  let guard = 0;
  while (changed && guard < 20) {
    changed = false;
    guard++;
    out = out.replace(
      /\{\{([#^])([^{}]+?)\}\}([\s\S]*?)\{\{\/\2\}\}/g,
      (_match, kind: '#' | '^', rawName: string, inner: string) => {
        changed = true;
        const fieldName = rawName.trim();
        const empty = isFieldEmpty(values[fieldName]);
        if (kind === '#') {
          return empty ? '' : inner;
        }
        return empty ? inner : '';
      }
    );
  }

  // Replace {{FrontSide}}
  out = out.replace(/\{\{\s*FrontSide\s*\}\}/g, frontSideHtml);

  // Replace raw/unescaped triple-mustache {{{Field}}}
  out = out.replace(/\{\{\{([^{}]+?)\}\}\}/g, (_match, rawName: string) => {
    const fieldName = rawName.trim();
    return String(values[fieldName] ?? '');
  });

  // Replace {{text:Field}} or {{Field}}
  out = out.replace(/\{\{([^{}]+?)\}\}/g, (_match, rawExpr: string) => {
    const expr = rawExpr.trim();
    if (!expr || expr.startsWith('#') || expr.startsWith('^') || expr.startsWith('/')) {
      return '';
    }
    const colonIdx = expr.indexOf(':');
    const fieldName = colonIdx !== -1 ? expr.slice(colonIdx + 1).trim() : expr;
    if (fieldName in values) {
      return escapeHtml(values[fieldName] ?? '');
    }
    return '';
  });

  return out;
}

const MATH_TOKEN_RE = /(\\\[[\s\S]*?\\\]|\\\([\s\S]*?\\\)|\$\$[\s\S]*?\$\$)/g;

/**
 * Renders LaTeX delimiters in text nodes of an HTML string using KaTeX
 * without touching HTML tags or attributes.
 */
export function renderMathInHtml(html: string): string {
  if (!html || (!html.includes('\\(') && !html.includes('\\[') && !html.includes('$$'))) {
    return html;
  }
  // Split HTML into tags and text segments
  return html.replace(/(<[^>]+>)|([^<]+)/g, (match, tag: string | undefined, text: string | undefined) => {
    if (tag) return tag;
    if (!text) return match;
    if (!text.includes('\\(') && !text.includes('\\[') && !text.includes('$$')) {
      return text;
    }
    return text.replace(MATH_TOKEN_RE, (token) => {
      let tex = '';
      let displayMode = false;
      if (token.startsWith('\\[') && token.endsWith('\\]')) {
        tex = token.slice(2, -2).trim();
        displayMode = true;
      } else if (token.startsWith('$$') && token.endsWith('$$')) {
        tex = token.slice(2, -2).trim();
        displayMode = true;
      } else if (token.startsWith('\\(') && token.endsWith('\\)')) {
        tex = token.slice(2, -2).trim();
        displayMode = false;
      }
      if (!tex) return token;
      // Unescape basic HTML entities inside the LaTeX formula (e.g. &lt; -> <)
      const decodedTex = tex
        .replace(/&lt;/g, '<')
        .replace(/&gt;/g, '>')
        .replace(/&amp;/g, '&')
        .replace(/&quot;/g, '"')
        .replace(/&#39;/g, "'");
      try {
        return katex.renderToString(decodedTex, {
          displayMode,
          throwOnError: false,
          strict: false,
        });
      } catch {
        return token;
      }
    });
  });
}

export function extractCssImports(css: string): { imports: string[]; rest: string } {
  const imports: string[] = [];
  const restLines: string[] = [];
  for (const line of String(css || '').split(/\r?\n/)) {
    const trimmed = line.trim();
    if (trimmed.startsWith('@import ') && trimmed.includes(';')) {
      imports.push(trimmed);
    } else {
      restLines.push(line);
    }
  }
  return { imports, rest: restLines.join('\n') };
}

export function normalizeCardCss(css: string): string {
  if (!css) return '';
  return String(css)
    .replace(/(?<![.\w#-])card\b/g, '.card')
    .replace(/(?<![.\w#-])question\b/g, '.anki-question');
}

export function mergeAnkiCss(userCss: string): string {
  const { imports, rest } = extractCssImports(normalizeCardCss(userCss));
  const parts: string[] = [];
  if (imports.length) parts.push(imports.join('\n'));
  parts.push(BASE_CARD_CSS.trim());
  parts.push(FIELD_STYLES_CSS.trim());
  if (rest.trim()) {
    parts.push(rest.trim());
  } else {
    parts.push(DEFAULT_UNSTYLED_QA_CSS.trim());
  }
  return parts.join('\n\n');
}

function prefixSelectorList(selectorText: string, scope: string): string {
  return String(selectorText)
    .split(',')
    .map((part) => {
      const trimmed = part.trim();
      if (!trimmed) return '';
      if (/^(?::root|body|html)(?=$|[\s.:#[>+~])/i.test(trimmed)) {
        return trimmed.replace(/^(?::root|body|html)/i, scope);
      }
      if (trimmed.startsWith(scope)) {
        return trimmed;
      }
      return `${scope} ${trimmed}`;
    })
    .filter(Boolean)
    .join(', ');
}

function isolatePreviewDeclarations(cssBody: string): string {
  return String(cssBody)
    .replace(/(\bposition\s*:\s*)fixed\b/gi, '$1absolute')
    .replace(/(\d+(?:\.\d+)?|\.\d+)(?:d|s|l)?v[hw]\b/gi, '$1%');
}

/**
 * Isolates arbitrary Anki card CSS inside a scope selector (`.deck-preview-scope`)
 * so user rules like `.card`, `body`, `:root`, `.anki-field`, `position: fixed`,
 * and viewport units (`100vh`/`100dvh`) never leak out of the card container.
 */
export function scopePreviewCss(css: string, scope: string): string {
  const source = normalizeCardCss(String(css || '')).replace(/\/\*[\s\S]*?\*\//g, '');
  if (!source.trim()) return '';

  const parse = (src: string): string => {
    let pos = 0;
    const out: string[] = [];

    const readBlock = () => {
      const start = ++pos;
      let depth = 0;
      while (pos < src.length) {
        const ch = src[pos];
        if (ch === '{') {
          depth++;
        } else if (ch === '}') {
          if (depth === 0) {
            const content = src.slice(start, pos);
            pos++;
            return content;
          }
          depth--;
        }
        pos++;
      }
      return src.slice(start);
    };

    while (pos < src.length) {
      if (/\s/.test(src[pos])) {
        pos++;
        continue;
      }
      if (src[pos] === '@') {
        let end = pos;
        while (end < src.length && src[end] !== '{' && src[end] !== ';') end++;
        const head = src.slice(pos, end).trim();
        pos = end;
        if (src[pos] === '{') {
          const body = readBlock();
          out.push(
            /^@(media|supports|layer|container|scope)\b/i.test(head)
              ? `${head} {${parse(body)}}`
              : `${head} {${isolatePreviewDeclarations(body)}}`
          );
        } else {
          pos++;
          out.push(`${head};`);
        }
        continue;
      }
      const selectorEnd = src.indexOf('{', pos);
      if (selectorEnd === -1) break;
      const selectors = src.slice(pos, selectorEnd);
      pos = selectorEnd;
      const body = readBlock();
      out.push(`${prefixSelectorList(selectors, scope)}{${isolatePreviewDeclarations(body)}}`);
    }
    return out.join('\n');
  };

  return parse(source).trim();
}

export const ANKI_FIELDS_STACK_CSS = `
#qa,
.anki-fields-stack {
  display: block;
  width: 100%;
  max-width: 100%;
  margin: auto;
  box-sizing: border-box;
}
#qa > :not(style):not(script),
.anki-fields-stack > :not(style):not(script) {
  margin-left: auto;
  margin-right: auto;
}
#qa > hr,
#qa > hr#answer,
.anki-fields-stack > hr,
.anki-fields-stack > hr#answer {
  width: 100%;
  margin-left: auto;
  margin-right: auto;
}
.anki-fields-stack > .anki-question,
.anki-fields-stack > .anki-field {
  margin-left: auto;
  margin-right: auto;
}
`;

export interface PreviewRenderResult {
  frontHtml: string;
  backHtml: string;
  scopedCss: string;
}

export function buildPreviewRender(params: {
  card: Flashcard;
  fieldNames?: string[];
  templates?: CardTemplate[];
  userCss?: string;
  frontHtml?: string;
  backHtml?: string;
  scopeSelector?: string;
}): PreviewRenderResult {
  const {
    card,
    fieldNames,
    templates,
    userCss = '',
    frontHtml: styleFrontHtml = '',
    backHtml: styleBackHtml = '',
    scopeSelector = '.deck-preview-scope',
  } = params;
  const names = resolveFieldNames([card], fieldNames);
  const values: Record<string, string> = {};
  for (const name of names) {
    values[name] = String(card.values?.[name] ?? '');
  }

  const hasShell = Boolean((styleFrontHtml && styleFrontHtml.trim()) || (styleBackHtml && styleBackHtml.trim()));
  const customTpl = templates && templates[0] && (templates[0].qfmt || templates[0].afmt)
    ? templates[0]
    : null;
  const shellTpl = buildCardTemplates(names, styleFrontHtml, styleBackHtml)[0];
  const qfmt = (hasShell ? shellTpl?.qfmt : customTpl?.qfmt?.trim() || shellTpl?.qfmt) || '';
  const afmt = (hasShell ? shellTpl?.afmt : customTpl?.afmt?.trim() || shellTpl?.afmt) || '';

  const rawFront = renderAnkiTemplate(qfmt, values);
  const frontHtml = renderMathInHtml(rawFront);
  const rawBack = renderAnkiTemplate(afmt, values, rawFront);
  const backHtml = renderMathInHtml(rawBack);

  const mergedCss = mergeAnkiCss(userCss);
  const guardCss = `
${ANKI_FIELDS_STACK_CSS}
${!String(userCss || '').trim() ? DEFAULT_UNSTYLED_QA_CSS : ''}
.card {
  margin-left: auto;
  margin-right: auto;
  min-height: 100% !important;
  height: auto !important;
  overflow-x: hidden !important;
  overflow-y: visible !important;
}
`;
  const scopedCss = [
    scopePreviewCss(mergedCss, scopeSelector),
    scopePreviewCss(guardCss, scopeSelector),
  ]
    .filter(Boolean)
    .join('\n');

  return { frontHtml, backHtml, scopedCss };
}

let cachedKatexCss: string | null = null;

/**
 * Extracts KaTeX `@font-face` and `.katex` CSS rules from the active document
 * so isolated `<iframe srcDoc>` cards render pre-compiled KaTeX math faithfully.
 */
export function extractKatexDocumentCss(): string {
  if (cachedKatexCss !== null) return cachedKatexCss;
  if (typeof document === 'undefined' || !document.styleSheets) return '';
  const rules: string[] = [];
  for (const sheet of Array.from(document.styleSheets)) {
    let cssRules: CSSRuleList | undefined;
    try {
      cssRules = sheet.cssRules;
    } catch {
      continue;
    }
    if (!cssRules) continue;
    for (const rule of Array.from(cssRules)) {
      const text = rule.cssText || '';
      if (!text) continue;
      if (text.includes('KaTeX') || text.includes('.katex')) {
        rules.push(text);
      }
    }
  }
  cachedKatexCss = rules.join('\n');
  return cachedKatexCss;
}

/**
 * Builds a complete, Anki-Desktop-faithful standalone HTML document for
 * rendering a single card face inside a sandboxed `<iframe srcDoc>`.
 */
export function buildAnkiIframeSrcDoc(params: {
  bodyHtml: string;
  userCss?: string;
  katexCss?: string;
  baseHref?: string;
  extraCss?: string;
  nightMode?: boolean;
}): string {
  const {
    bodyHtml,
    userCss = '',
    katexCss = '',
    baseHref = '',
    extraCss = '',
    nightMode = false,
  } = params;
  const mergedCss = mergeAnkiCss(userCss);
  // Prevent closing `</style>` tag injection in style elements
  const safeCss = mergedCss.replace(/<\/style/gi, '<\\/style');
  const safeKatexCss = katexCss.replace(/<\/style/gi, '<\\/style');
  const safeExtraCss = extraCss.replace(/<\/style/gi, '<\\/style');
  const baseTag = baseHref ? `<base href="${escapeHtml(baseHref)}">` : '';

  const iframeFrameRules = `
*, *::before, *::after {
  box-sizing: border-box;
}
html {
  margin: 0;
  padding: 0;
  height: 100%;
  overflow: hidden !important;
}
body.card {
  width: 100%;
  margin-left: auto;
  margin-right: auto;
  min-height: 100% !important;
  height: 100% !important;
  overflow-y: auto !important;
  overflow-x: hidden !important;
  scrollbar-width: thin;
  scrollbar-color: rgba(148, 163, 184, 0.35) transparent;
}
body.card::-webkit-scrollbar {
  width: 6px;
}
body.card::-webkit-scrollbar-track {
  background: transparent;
}
body.card::-webkit-scrollbar-thumb {
  background: rgba(148, 163, 184, 0.35);
  border-radius: 9999px;
}
${ANKI_FIELDS_STACK_CSS}
${!String(userCss || '').trim() ? DEFAULT_UNSTYLED_QA_CSS : ''}
`;

  return [
    '<!DOCTYPE html>',
    '<html lang="uk">',
    '<head>',
    '<meta charset="utf-8">',
    baseTag,
    safeKatexCss ? `<style>${safeKatexCss}</style>` : '',
    `<style>${safeCss}\n${iframeFrameRules}${safeExtraCss ? `\n${safeExtraCss}` : ''}</style>`,
    '</head>',
    `<body class="${nightMode ? 'card nightMode' : 'card'}">`,
    `<div id="qa" class="anki-fields-stack">${bodyHtml}</div>`,
    '</body>',
    '</html>',
  ]
    .filter(Boolean)
    .join('\n');
}

/**
 * Summarizes real CSS properties of a synced Anki style without inventing details.
 */
export function describeStyleCss(css: string, lang: Language = getCurrentLang()): string {
  const raw = String(css || '').trim();
  if (!raw) return translate('css.standardAnki', undefined, lang);

  const parts: string[] = [];
  const bgMatch = raw.match(/background(?:-color)?\s*:\s*([^;!\n}]+)/i);
  if (bgMatch) {
    const bg = bgMatch[1].trim();
    const hexMatch = bg.match(/#([0-9a-f]{3,8})\b/i);
    if (hexMatch) {
      let hex = hexMatch[1];
      if (hex.length === 3) hex = hex.split('').map((c) => c + c).join('');
      if (hex.length >= 6) {
        const r = parseInt(hex.slice(0, 2), 16);
        const g = parseInt(hex.slice(2, 4), 16);
        const b = parseInt(hex.slice(4, 6), 16);
        const lum = (0.299 * r + 0.587 * g + 0.114 * b) / 255;
        parts.push(
          translate(lum < 0.45 ? 'css.darkBg' : 'css.lightBg', undefined, lang)
        );
      }
    } else if (/gradient/i.test(bg)) {
      parts.push(translate('css.gradient', undefined, lang));
    }
  }

  if (/@keyframes\b/i.test(raw)) {
    parts.push(translate('css.animation', undefined, lang));
  }

  const ruleCount = (raw.match(/\{/g) || []).length;
  if (ruleCount > 0) {
    parts.push(formatCount(ruleCount, 'rules', lang));
  }

  return parts.length > 0 ? parts.join(' · ') : translate('css.custom', undefined, lang);
}

export interface VirtualScaleMetrics {
  scale: number;
  width: number;
  height: number;
}

/**
 * Computes proportional CSS transform scaling so a virtual desktop viewport
 * (e.g. 960px wide) fits into a compact preview container without distorting
 * fixed-width cards or background proportions.
 */
export function computeVirtualScale(
  containerWidth: number,
  containerHeight: number,
  virtualWidth?: number
): VirtualScaleMetrics | null {
  if (!virtualWidth || virtualWidth <= 0 || containerWidth <= 0) {
    return null;
  }
  const scale = Math.min(1, containerWidth / virtualWidth);
  const height =
    containerHeight > 0 ? Math.max(1, containerHeight / scale) : Math.round(virtualWidth * 0.625);
  return {
    scale,
    width: virtualWidth,
    height,
  };
}

export { escapeRegExp };
