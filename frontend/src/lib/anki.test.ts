import test from 'node:test';
import assert from 'node:assert/strict';
import type { Flashcard } from '../demo/types';
import {
  buildAnkiIframeSrcDoc,
  computeVirtualScale,
  buildCardTemplates,
  buildPreviewRender,
  canMergeCards,
  cardEntries,
  describeStyleCss,
  isFieldEmpty,
  mergeAnkiCss,
  normalizeCardCss,
  normalizeMathDelimiters,
  renderAnkiTemplate,
  renderMathInHtml,
  resolveFieldNames,
  scopePreviewCss,
} from './anki';

test('resolveFieldNames preserves explicit field order and skips structural keys', () => {
  const cards: Flashcard[] = [
    {
      id: 'c1',
      fieldNames: ['Термін', 'Означення', 'Формула', 'Пояснення', 'Приклад'],
      values: {
        Термін: 'Теорема Штейнера',
        Означення: 'Момент інерції відносно довільної осі',
        Формула: '\\(J = J_c + m d^2\\)',
        Пояснення: 'Використовується для паралельного переносу осі.',
        Приклад: 'Диск навколо краю',
      },
    },
  ];
  assert.deepEqual(resolveFieldNames(cards), [
    'Термін',
    'Означення',
    'Формула',
    'Пояснення',
    'Приклад',
  ]);
  assert.deepEqual(cardEntries(cards[0]), [
    ['Термін', 'Теорема Штейнера'],
    ['Означення', 'Момент інерції відносно до довільної осі'.replace('до довільної', 'довільної')],
    ['Формула', '\\(J = J_c + m d^2\\)'],
    ['Пояснення', 'Використовується для паралельного переносу осі.'],
    ['Приклад', 'Диск навколо краю'],
  ]);
});

test('isFieldEmpty filters placeholder tokens cleanly', () => {
  assert.equal(isFieldEmpty(''), true);
  assert.equal(isFieldEmpty('   '), true);
  assert.equal(isFieldEmpty('—'), true);
  assert.equal(isFieldEmpty('немає'), true);
  assert.equal(isFieldEmpty('n/a'), true);
  assert.equal(isFieldEmpty('Формула тут'), false);
});

test('canMergeCards enforces identical ordered field lists', () => {
  assert.equal(canMergeCards(['Питання', 'Відповідь'], ['Питання', 'Відповідь']), true);
  assert.equal(
    canMergeCards(['Питання', 'Відповідь'], ['Питання', 'Відповідь', 'Формула']),
    false
  );
  assert.equal(canMergeCards(['Питання', 'Відповідь'], []), true);
});

test('normalizeMathDelimiters wraps bare LaTeX equations for Anki/KaTeX', () => {
  const out = normalizeMathDelimiters('F = \\frac{G m_1 m_2}{r^2}');
  assert.match(out, /^\\\(.*\\\)$/);
  assert.equal(normalizeMathDelimiters('\\(E = mc^2\\)'), '\\(E = mc^2\\)');
});

test('renderAnkiTemplate handles {{#Field}}, {{^Field}}, {{FrontSide}}, and escaping', () => {
  const tpl =
    '{{#Формула}}<div class="f">{{Формула}}</div>{{/Формула}}' +
    '{{^Формула}}<div class="empty">none</div>{{/Формула}}' +
    '<div>{{Примітка}}</div>';

  const renderedWithFormula = renderAnkiTemplate(tpl, {
    Формула: 'E = mc^2 & a < b',
    Примітка: '<script>alert(1)</script>',
  });
  assert.ok(renderedWithFormula.includes('<div class="f">E = mc^2 &amp; a &lt; b</div>'));
  assert.ok(!renderedWithFormula.includes('<div class="empty">'));
  assert.ok(renderedWithFormula.includes('&lt;script&gt;alert(1)&lt;/script&gt;'));

  const renderedWithoutFormula = renderAnkiTemplate(tpl, {
    Формула: '—',
    Примітка: 'OK',
  });
  assert.ok(!renderedWithoutFormula.includes('<div class="f">'));
  assert.ok(renderedWithoutFormula.includes('<div class="empty">none</div>'));

  const backWithFrontSide = renderAnkiTemplate('{{FrontSide}}<hr id="answer">{{Відповідь}}', {
    Відповідь: '42',
  }, '<div>Question?</div>');
  assert.equal(backWithFrontSide, '<div>Question?</div><hr id="answer">42');
});

test('buildCardTemplates generates 5-field Anki templates without dropping fields', () => {
  const names = ['Питання', 'Відповідь', 'Формула', 'Пояснення', 'Приклад'];
  const templates = buildCardTemplates(names);
  assert.equal(templates.length, 1);
  assert.ok(templates[0].qfmt?.includes('{{Питання}}'));
  for (const backField of names.slice(1)) {
    assert.ok(templates[0].afmt?.includes(`{{#${backField}}}`));
    assert.ok(templates[0].afmt?.includes(`{{${backField}}}`));
    assert.ok(templates[0].afmt?.includes(`data-field="${backField}"`));
  }
});

test('scopePreviewCss isolates .card, body, :root, and @media without leaking outside scope', () => {
  const rawCss = `
    /* theme */
    @import url("https://fonts.googleapis.com/css2?family=Inter&display=swap");
    :root { --accent: #2563eb; }
    body, .card { font-family: Georgia, serif; color: #111; }
    question { font-weight: 700; }
    @media (max-width: 600px) {
      .card { font-size: 16px; }
    }
    @keyframes fadeIn {
      from { opacity: 0; }
      to { opacity: 1; }
    }
  `;
  assert.match(normalizeCardCss('question { color: red; }'), /\.anki-question/);

  const scoped = scopePreviewCss(rawCss, '#preview-anki-scope');
  assert.ok(scoped.includes('#preview-anki-scope{ --accent: #2563eb; }'));
  assert.ok(scoped.includes('#preview-anki-scope, #preview-anki-scope .card{'));
  assert.ok(scoped.includes('#preview-anki-scope .anki-question{'));
  assert.ok(scoped.includes('@media (max-width: 600px) {#preview-anki-scope .card{'));
  assert.ok(scoped.includes('@keyframes fadeIn {'));
  assert.ok(!scoped.includes('\nbody'));

  const merged = mergeAnkiCss('.card { background: #101216; color: #eef2ff; }');
  assert.ok(merged.includes('.anki-field'));
  assert.ok(merged.includes('background: #101216'));
});

test('renderMathInHtml and buildPreviewRender render KaTeX + all 5 card fields', () => {
  const mathHtml = renderMathInHtml('<div>\\(J = J_c + m d^2\\)</div>');
  assert.ok(mathHtml.includes('class="katex"'));

  const card: Flashcard = {
    id: 'phys-1',
    fieldNames: ['Питання', 'Відповідь', 'Формула', 'Пояснення', 'Теги'],
    values: {
      Питання: 'Як формулюється теорема Штейнера?',
      Відповідь: 'Момент інерції відносно паралельної осі.',
      Формула: '\\(J = J_c + m d^2\\)',
      Пояснення: 'Враховує відстань d між осями.',
      Теги: 'механіка фізика',
    },
  };

  const rendered = buildPreviewRender({
    card,
    userCss: '.card { background: #fff8ed; }',
    scopeSelector: '.deck-preview-scope',
  });

  assert.ok(rendered.frontHtml.includes('Як формулюється теорема Штейнера?'));
  assert.ok(rendered.backHtml.includes('Момент інерції відносно паралельної осі.'));
  assert.ok(rendered.backHtml.includes('class="katex"'));
  assert.ok(rendered.backHtml.includes('Враховує відстань d між осями.'));
  assert.ok(rendered.backHtml.includes('механіка фізика'));
  assert.ok(rendered.scopedCss.includes('.deck-preview-scope .card{'));
  assert.ok(rendered.scopedCss.includes('#fff8ed'));
});

test('scopePreviewCss traps starry position:fixed, 100vh/100dvh, and body pseudo-elements inside preview frame', () => {
  const starryCss = `
    body::before {
      content: "";
      position: fixed;
      inset: 0;
      width: 100vw;
      height: 100dvh;
      background: radial-gradient(#fff 1px, transparent 1px);
    }
    .card {
      position: relative;
      min-height: 100vh;
    }
    .stars {
      position: fixed !important;
      height: 100vh;
    }
    @keyframes twinkle {
      0% { transform: translateY(100vh); }
      100% { transform: translateY(0); }
    }
  `;
  const scoped = scopePreviewCss(starryCss, '#preview-anki-scope');
  assert.ok(scoped.includes('#preview-anki-scope::before{'));
  assert.ok(scoped.includes('#preview-anki-scope .stars{'));
  assert.ok(!/position\s*:\s*fixed\b/i.test(scoped));
  assert.ok(scoped.includes('position: absolute'));
  assert.ok(scoped.includes('position: absolute !important'));
  assert.ok(!/\d+(?:d|s|l)?v[hw]\b/i.test(scoped));
  assert.ok(scoped.includes('height: 100%'));
  assert.ok(scoped.includes('min-height: 100%'));
  assert.ok(scoped.includes('width: 100%'));
  assert.ok(scoped.includes('translateY(100%)'));
});

test('buildAnkiIframeSrcDoc builds full standalone Anki document and escapes style tags', () => {
  const sixSevenCss = `
    html, body { display: flex !important; width: 100%; height: 100%; background: #030712 !important; }
    .card::before { position: fixed; inset: 0; }
    .hud-container { padding: 36px 30px; }
  `;
  const doc = buildAnkiIframeSrcDoc({
    bodyHtml: '<div class="hud-container">Фізика • Екзамен</div>',
    userCss: sixSevenCss,
    katexCss: '.katex { display: inline-block; }',
    baseHref: 'http://127.0.0.1:8000/',
  });

  assert.ok(doc.startsWith('<!DOCTYPE html>'));
  assert.ok(doc.includes('<base href="http://127.0.0.1:8000/">'));
  assert.ok(doc.includes('.katex { display: inline-block; }'));
  assert.ok(doc.includes('html, body { display: flex !important;'));
  assert.ok(doc.includes('overflow-y: auto !important;'));
  assert.ok(
    doc.includes(
      '<body class="card">\n<div id="qa" class="anki-fields-stack"><div class="hud-container">Фізика • Екзамен</div></div>\n</body>'
    )
  );
  assert.ok(doc.includes('.anki-fields-stack {'));
  assert.ok(doc.includes('display: block;'));

  const injectedDoc = buildAnkiIframeSrcDoc({
    bodyHtml: '<p>safe</p>',
    userCss: '.card {}</style><script>alert(1)</script>',
  });
  assert.ok(!injectedDoc.includes('</style><script>'));
});

test('multi-field back card under flex html/body/.card without flex-direction:column stacks vertically via .anki-fields-stack', () => {
  const flexRowTrapCss = `
    html, body { display: flex; justify-content: center; align-items: center; }
    .card {
      display: flex !important;
      justify-content: center !important;
      align-items: center !important;
      height: 100vh;
    }
  `;
  const multiFieldCard: Flashcard = {
    id: 'multi-1',
    fieldNames: ['FrontSide', 'BACK', 'EXTRA'],
    values: {
      FrontSide: 'Питання на лицьовій стороні',
      BACK: 'Основна відповідь',
      EXTRA: 'Додаткове пояснення та приклад',
    },
  };

  const rendered = buildPreviewRender({
    card: multiFieldCard,
    userCss: flexRowTrapCss,
    scopeSelector: '#preview-anki-scope',
  });

  // Scoped output for PreviewModal wraps content inside block .anki-fields-stack and un-crushes <hr id="answer">
  assert.ok(rendered.scopedCss.includes('#preview-anki-scope .anki-fields-stack'));
  assert.ok(rendered.scopedCss.includes('display: block;'));
  assert.ok(rendered.scopedCss.includes('#preview-anki-scope .anki-fields-stack > hr#answer'));
  assert.ok(rendered.scopedCss.includes('width: 100%;'));
  assert.ok(rendered.backHtml.includes('<hr id="answer">'));
  assert.ok(rendered.backHtml.includes('Основна відповідь'));
  assert.ok(rendered.backHtml.includes('Додаткове пояснення та приклад'));

  // Standalone iframe output puts all 3 back elements inside one block #qa.anki-fields-stack container on <body class="card">
  const doc = buildAnkiIframeSrcDoc({
    bodyHtml: rendered.backHtml,
    userCss: flexRowTrapCss,
  });
  const cardMatch = doc.match(/<body class="card">\s*([\s\S]*?)\s*<\/body>/);
  assert.ok(cardMatch, 'Card body wrapper must exist in iframe doc');
  assert.ok(
    cardMatch[1].startsWith('<div id="qa" class="anki-fields-stack">'),
    'Only a single .anki-fields-stack block child may sit inside flex .card'
  );
  assert.ok(doc.includes('min-height: 100% !important;'));
});

test('describeStyleCss summarizes dark/light theme, animations, and rule count', () => {
  assert.equal(describeStyleCss(''), 'Стандартне оформлення Anki');
  const darkDesc = describeStyleCss(
    '@keyframes starSnowFall { from {} to {} } html, body { background: #030712; } .card { color: #fff; }'
  );
  assert.ok(darkDesc.includes('Темний фон'));
  assert.ok(darkDesc.includes('Анімація'));
  assert.ok(darkDesc.includes('CSS-правил'));

  const lightDesc = describeStyleCss('.card { background-color: #f9f9f9; color: #333; }');
  assert.ok(lightDesc.includes('Світлий фон'));
});

test('scopePreviewCss and buildAnkiIframeSrcDoc preserve base64 SVG data URIs and inline SVG', () => {
  const svgCss = '.card::before { position: fixed; inset: 0; background-image: url("data:image/svg+xml;base64,PHN2Zz48Y2lyY2xlLz48L3N2Zz4="); }';
  const scoped = scopePreviewCss(svgCss, '#preview-anki-scope');
  assert.ok(scoped.includes('url("data:image/svg+xml;base64,PHN2Zz48Y2lyY2xlLz48L3N2Zz4=")'));

  const doc = buildAnkiIframeSrcDoc({
    bodyHtml: '<svg class="decor-bg" viewBox="0 0 100 100"><path d="M0 0h100"/></svg><div class="q">Питання</div>',
    userCss: svgCss,
  });
  assert.ok(doc.includes('<svg class="decor-bg"'));
  assert.ok(doc.includes('url("data:image/svg+xml;base64,PHN2Zz48Y2lyY2xlLz48L3N2Zz4=")'));
});



test('buildAnkiIframeSrcDoc enforces single body scrollbar without double scroll', () => {
  const doc = buildAnkiIframeSrcDoc({
    bodyHtml: '<div>Питання</div>',
    userCss: 'html, body { overflow-y: auto; } .card { overflow-y: auto; height: 100vh; }',
  });
  assert.ok(doc.includes('overflow: hidden !important;'));
  assert.ok(doc.includes('overflow-y: auto !important;'));
  assert.ok(doc.includes('scrollbar-width: thin;'));
});

test('buildPreviewRender injects all deck fields into style frontHtml/backHtml {{CONTENT}} shell', () => {
  const card: Flashcard = {
    id: 'minka-1',
    fieldNames: ['Термін', 'Коротка відповідь', 'Ширше пояснення', 'Категорія'],
    values: {
      Термін: 'Security-мислення',
      'Коротка відповідь': 'Підхід до проєктування із захистом за замовчуванням',
      'Ширше пояснення': 'Аналіз загроз на кожному етапі розробки',
      Категорія: 'Кібербезпека',
    },
  };
  const rendered = buildPreviewRender({
    card,
    fieldNames: card.fieldNames,
    userCss: '.jp-bg-svg { position: fixed; inset: 0; } .card-container { position: relative; z-index: 2; }',
    frontHtml: '<svg class="jp-bg-svg" viewBox="0 0 100 100"><circle cx="50" cy="50" r="30"/></svg><div class="card-container">{{CONTENT}}</div>',
    backHtml: '<svg class="jp-bg-svg" viewBox="0 0 100 100"><circle cx="50" cy="50" r="30"/></svg><div class="card-container">{{CONTENT}}</div>',
  });
  assert.ok(rendered.frontHtml.includes('<svg class="jp-bg-svg"'));
  assert.ok(rendered.frontHtml.includes('<div class="card-container"><div class="anki-question'));
  assert.ok(rendered.frontHtml.includes('Security-мислення'));
  assert.ok(rendered.backHtml.includes('<svg class="jp-bg-svg"'));
  assert.ok(rendered.backHtml.includes('Коротка відповідь'));
  assert.ok(rendered.backHtml.includes('Ширше пояснення'));
  assert.ok(rendered.backHtml.includes('Категорія'));
});

test('buildAnkiIframeSrcDoc toggles .nightMode on body.card and computeVirtualScale scales 960px desktop into 380x210 box', () => {
  const dayDoc = buildAnkiIframeSrcDoc({
    bodyHtml: '<div class="card-container">День</div>',
    userCss: '.nightMode .card-container { background: #12101c; }',
  });
  assert.ok(dayDoc.includes('<body class="card">'));
  assert.ok(!dayDoc.includes('<body class="card nightMode">'));

  const nightDoc = buildAnkiIframeSrcDoc({
    bodyHtml: '<div class="card-container">Ніч</div>',
    userCss: '.nightMode .card-container { background: #12101c; }',
    nightMode: true,
  });
  assert.ok(nightDoc.includes('<body class="card nightMode">'));

  assert.equal(computeVirtualScale(380, 210), null);
  const metrics = computeVirtualScale(380, 210, 960);
  assert.ok(metrics !== null);
  assert.equal(metrics.width, 960);
  assert.ok(Math.abs(metrics.scale - 380 / 960) < 1e-6);
  assert.ok(Math.abs(metrics.height - 210 / (380 / 960)) < 1e-4);
});

test('custom styled cards are centered deterministically without 40em .card trap', () => {
  const styledCss = `
    body, .card {
      margin: 0;
      padding: 20px;
      display: flex;
      justify-content: center;
      align-items: center;
      background: #0f172a;
    }
    .card-container {
      max-width: 600px;
      padding: 24px;
    }
  `;

  // Styled CSS must NOT inherit max-width: 40em on .card
  const mergedStyled = mergeAnkiCss(styledCss);
  assert.ok(!mergedStyled.includes('max-width: 40em'));

  // Empty CSS keeps comfortable 40em reading width on #qa
  const mergedEmpty = mergeAnkiCss('');
  assert.ok(mergedEmpty.includes('#qa'));
  assert.ok(mergedEmpty.includes('max-width: 40em'));

  // Iframe preview centers both body.card and direct #qa shell children (.card-container)
  const doc = buildAnkiIframeSrcDoc({
    bodyHtml: '<div class="card-container"><div class="anki-question">Питання</div></div>',
    userCss: styledCss,
  });
  assert.ok(!doc.includes('max-width: 40em'));
  assert.ok(doc.includes('#qa > :not(style):not(script)'));
  assert.ok(doc.includes('margin-left: auto;'));
  assert.ok(doc.includes('margin-right: auto;'));

  // Scoped PreviewModal render also centers .card and direct #qa shell children
  const rendered = buildPreviewRender({
    card: {
      id: 'c-center',
      fieldNames: ['Питання', 'Відповідь'],
      values: { Питання: 'Q', Відповідь: 'A' },
    },
    userCss: styledCss,
    frontHtml: '<div class="card-container">{{CONTENT}}</div>',
    scopeSelector: '#preview-anki-scope',
  });
  assert.ok(!rendered.scopedCss.includes('max-width: 40em'));
  assert.ok(rendered.scopedCss.includes('#preview-anki-scope #qa > :not(style):not(script)'));
});
