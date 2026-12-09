/**
 * Math/LaTeX normalization - ported from js/model.js
 */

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
  'pmatrix', 'bmatrix', 'vmatrix', 'matrix', 'cases', 'aligned'
]);

/** \pi, \alpha, ..., \cdot — команда зі словника. */
const MATH_COMMAND_RE = /\\([A-Za-z]+)(\{)?/g;
/**
 * x^2, a_{ij}, R^2 — степінь або індекс, типові для навчальних полів.
 *
 * (?<!\d\.) — інакше під роздільник потрапив би десятковий дріб: у «0.5^3»
 * степінь має саме п'ятка, а не число 0.5.
 */
const MATH_POWER_RE = /(?<!\d\.)[A-Za-z0-9)\]]\s*[\^_]/g;
/**
 * Символи, всередину яких математика має право «заходити».
 * Крапка тут потрібна для десяткових дробів: «0.5 + \pi» має бути цілком
 * формулою. Кирилиці в наборі немає — тому «Площа: S» не затягне слово.
 */
const MATH_EDGE_RE = /[A-Za-z0-9^(){}\[\]\\=+\-./<>|'\s]/;
/** Занадто довгий шматок — точно не формула, а випадково спійманий текст. */
const MATH_MAX_LENGTH = 300;

/**
 * Нормалізує одне значення поля. Ідемпотентна: вже обгорнуте не торкається.
 */
export function normalizeMathDelimiters(value: string): string {
  const text = String(value == null ? '' : value);
  if (!text) return text;
  // Модель вже вміла — не чіпаємо. Тут же зупиняємось на $: Anki його не
  // розуміє, але розбирати чужі помилки ми не наймемо.
  if (text.includes('\\(') || text.includes('\\[') || text.includes('$')) return text;

  const marks: [number, number][] = [];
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

  // Розширюємо межі на сусідні символи математики, але не за кіпцем слово:
  // кирилиця в набір не входить, тож «Площа: S = \pi» не затягне «Площа».
  while (start > 0 && MATH_EDGE_RE.test(text[start - 1])) start--;
  while (end < text.length && MATH_EDGE_RE.test(text[end])) end++;

  // Прибираемо пробіли та пунктуацію, які виявилися усередині, — вони
  // належать звичайному тексту, а не формулі («Формула: x^2»).
  while (start < end && ' \t:;,.'.includes(text[start])) {
    // Крапка — лише тоді, коли це не десятковий дріб: у 0.5 її не чіпаємо.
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