import type {
  CardStyle,
  ChatSession,
  DeckNode,
  Flashcard,
  ModelChainEntry,
  ProcessEvent,
} from './types';

export const PHYSICS_CARDS: Flashcard[] = [
  {
    id: 'c-1',
    fieldNames: ['Питання', 'Відповідь', 'Формула', 'Примітка'],
    values: {
      Питання: 'Що таке абсолютна похибка вимірювання?',
      Відповідь:
        'Різниця між виміряним значенням фізичної величини та її істинним (або прийнятим за істинне) значенням.',
      Формула: 'Δx = |x - x₀|',
      Примітка: 'Вимірюється в тих самих одиницях, що й сама величина.',
    },
  },
  {
    id: 'c-2',
    fieldNames: ['Питання', 'Відповідь', 'Формула'],
    values: {
      Питання: 'Чим відрізняється відносна похибка від абсолютної?',
      Відповідь:
        'Відносна похибка — це відношення абсолютної похибки до істинного значення величини; зазвичай виражається у відсотках.',
      Формула: 'ε = (Δx / x₀) · 100%',
    },
  },
  {
    id: 'c-3',
    fieldNames: ['Питання', 'Відповідь', 'Примітка'],
    values: {
      Питання: 'Назва сталої або закономірно змінної похибки вимірювань?',
      Відповідь:
        'Систематична похибка — виникає через неточність приладу, метод вимірювання або невраховані зовнішні фактори.',
      Примітка: 'На відміну від випадкової, її можна усунути калібруванням або введенням поправок.',
    },
  },
  {
    id: 'c-4',
    fieldNames: ['Питання', 'Відповідь', 'Формула', 'Примітка'],
    values: {
      Питання: 'Що означає Jc у теоремі Штейнера?',
      Відповідь:
        'Момент інерції твердого тіла відносно осі, що проходить через його центр мас паралельно до заданої осі.',
      Формула: 'J = Jc + m · d²',
      Примітка: 'Де d — відстань між паралельними осями.',
    },
  },
  {
    id: 'c-5',
    fieldNames: ['Питання', 'Відповідь', 'Формула'],
    values: {
      Питання: 'Що інваріантне в усіх інерціальних системах (СТВ)?',
      Відповідь:
        'Швидкість світла у вакуумі (c) та просторово-часовий інтервал між двома подіями, а також закони фізики.',
      Формула: 'ds² = c²dt² - dx² - dy² - dz²',
    },
  },
  {
    id: 'c-6',
    fieldNames: ['Питання', 'Відповідь', 'Формула'],
    values: {
      Питання: 'Який вираз є означенням поляризованості діелектрика?',
      Відповідь:
        'Векторна фізична величина, що дорівнює сумарному електричному дипольному моменту одиниці обʼєму діелектрика.',
      Формула: 'P = (1 / ΔV) · Σ pᵢ',
    },
  },
  {
    id: 'c-7',
    fieldNames: ['Питання', 'Відповідь', 'Формула'],
    values: {
      Питання: 'Як повʼязані електричне зміщення D та напруженість E в ізотропному діелектрику?',
      Відповідь:
        'Вектор електричного зміщення прямо пропорційний вектору напруженості електричного поля.',
      Формула: 'D = ε₀ · ε · E',
    },
  },
  {
    id: 'c-8',
    fieldNames: ['Питання', 'Відповідь', 'Формула'],
    values: {
      Питання: 'Сформулюйте теорему Гауса для електростатичного поля у вакуумі.',
      Відповідь:
        'Потік вектора напруженості крізь довільну замкнену поверхню дорівнює алгебраїчній сумі зарядів усередині неї, поділеній на ε₀.',
      Формула: '∮ E · dS = Q_вн / ε₀',
    },
  },
  {
    id: 'c-9',
    fieldNames: ['Питання', 'Відповідь', 'Формула'],
    values: {
      Питання: 'Що визначає перший закон термодинаміки?',
      Відповідь:
        'Кількість теплоти, передана системі, йде на зміну її внутрішньої енергії та на виконання системою роботи проти зовнішніх сил.',
      Формула: 'δQ = dU + δA',
    },
  },
  {
    id: 'c-10',
    fieldNames: ['Питання', 'Відповідь', 'Формула'],
    values: {
      Питання: 'Чому дорівнює ККД ідеальної теплової машини Карно?',
      Відповідь:
        'Залежить виключно від абсолютних температур нагрівника та холодильника.',
      Формула: 'η = 1 - T₂ / T₁',
    },
  },
  {
    id: 'c-11',
    fieldNames: ['Питання', 'Відповідь', 'Формула'],
    values: {
      Питання: 'Який фізичний зміст сталої Больцмана k?',
      Відповідь:
        'Коефіцієнт пропорційності між абсолютною температурою та середньою кінетичною енергією теплового руху частинок.',
      Формула: 'k ≈ 1.38 · 10⁻²³ Дж/К',
    },
  },
  {
    id: 'c-12',
    fieldNames: ['Питання', 'Відповідь', 'Формула'],
    values: {
      Питання: 'Що описує закон Біо — Савара — Лапласа?',
      Відповідь:
        'Магнітну індукцію dB, створювану елементом провідника зі струмом I·dl на відстані r.',
      Формула: 'dB = (μ₀ / 4π) · (I [dl × r]) / r³',
    },
  },
  {
    id: 'c-13',
    fieldNames: ['Питання', 'Відповідь', 'Формула'],
    values: {
      Питання: 'Коли виникає явище електромагнітної індукції?',
      Відповідь:
        'При будь-якій зміні магнітного потоку крізь поверхню, обмежену замкненим провідним контуром.',
      Формула: 'ℰᵢ = -dΦ / dt',
    },
  },
  {
    id: 'c-14',
    fieldNames: ['Питання', 'Відповідь', 'Формула'],
    values: {
      Питання: 'Яка умова максимуму інтерференції двох когерентних хвиль?',
      Відповідь:
        'Оптична різниця ходу дорівнює цілому числу довжин хвиль (або парному числу півхвиль).',
      Формула: 'Δ = k · λ,  k = 0, ±1, ±2...',
    },
  },
  {
    id: 'c-15',
    fieldNames: ['Питання', 'Відповідь', 'Формула'],
    values: {
      Питання: 'Сформулюйте співвідношення невизначеностей Гейзенберга.',
      Відповідь:
        'Неможливо одночасно з довільною точністю визначити координату та імпульс мікрочастинки.',
      Формула: 'Δx · Δpₓ ≥ ħ / 2',
    },
  },
];

export const INITIAL_STYLES: CardStyle[] = [
  {
    id: 'style-editorial',
    name: 'Академічний чистий',
    description: 'Спокійна редакційна типографіка, чіткі формули та акцент на питанні без візуального шуму.',
    accentHex: '#4F7CFF',
    surfacePreview: 'editorial',
    cssSnippet: `.card { font-family: "Manrope", sans-serif; line-height: 1.6; }\n.question { font-family: "Lora", serif; font-size: 20px; }\n.formula { font-family: "JetBrains Mono", monospace; }`,
  },
  {
    id: 'style-minimal',
    name: 'Мінімал для швидкого повторення',
    description: 'Максимальна читабельність на телефоні, компактні відступи, миттєвий фокус на відповіді.',
    accentHex: '#10B981',
    surfacePreview: 'minimal',
    cssSnippet: `.card { font-family: "Manrope", sans-serif; padding: 20px; }\n.answer { border-top: 1px solid rgba(128,128,128,.2); padding-top: 14px; }`,
  },
  {
    id: 'style-academic',
    name: 'Формули та конспект',
    description: 'Окремий блок для виразів MathJax і приміток під основною відповіддю.',
    accentHex: '#D97757',
    surfacePreview: 'academic',
    cssSnippet: `.formula-box { background: rgba(217,119,87,.08); padding: 10px 14px; border-radius: 8px; }`,
  },
  {
    id: 'style-contrast',
    name: 'Високий контраст',
    description: 'Посилений контраст тексту для тривалого вечірнього навчання без втоми очей.',
    accentHex: '#8AB4F8',
    surfacePreview: 'contrast',
    cssSnippet: `.card { color: #F8FAFC; background: #141518; font-size: 17px; }`,
  },
];

export const INITIAL_DECKS: DeckNode[] = [
  {
    id: 'deck-zalik',
    parentId: null,
    title: 'Залік',
    cardCount: 15,
    styleId: 'style-editorial',
    updatedAt: 'Сьогодні, 14:20',
    cards: PHYSICS_CARDS,
  },
  {
    id: 'deck-npzib',
    parentId: null,
    title: 'НПЗІБ',
    cardCount: 0,
    styleId: 'style-editorial',
    updatedAt: 'Вчора',
    cards: [],
  },
  {
    id: 'deck-npzib-1',
    parentId: 'deck-npzib',
    title: 'Лекція 1 · Основи безпеки',
    cardCount: 42,
    styleId: 'style-minimal',
    updatedAt: '2 дні тому',
    cards: PHYSICS_CARDS.slice(0, 6),
  },
  {
    id: 'deck-npzib-2',
    parentId: 'deck-npzib',
    title: 'Лекція 2 · Криптографія',
    cardCount: 40,
    styleId: 'style-minimal',
    updatedAt: '3 дні тому',
    cards: PHYSICS_CARDS.slice(2, 8),
  },
  {
    id: 'deck-npzib-3',
    parentId: 'deck-npzib',
    title: 'Лекція 3 · Мережеві протоколи',
    cardCount: 18,
    styleId: 'style-academic',
    updatedAt: '4 дні тому',
    cards: PHYSICS_CARDS.slice(4, 9),
  },
  {
    id: 'deck-npzib-4',
    parentId: 'deck-npzib',
    title: 'Лекція 4 · Аутентифікація',
    cardCount: 34,
    styleId: 'style-editorial',
    updatedAt: '5 днів тому',
    cards: PHYSICS_CARDS.slice(6, 12),
  },
  {
    id: 'deck-npzib-5',
    parentId: 'deck-npzib',
    title: 'Лекція 5 · Політики доступу',
    cardCount: 27,
    styleId: 'style-editorial',
    updatedAt: 'Тиждень тому',
    cards: PHYSICS_CARDS.slice(8, 14),
  },
  {
    id: 'deck-physics',
    parentId: null,
    title: 'Фізика (2 семестр)',
    cardCount: 0,
    styleId: 'style-academic',
    updatedAt: '3 дні тому',
    cards: [],
  },
  {
    id: 'deck-physics-mech',
    parentId: 'deck-physics',
    title: 'Механіка та похибки',
    cardCount: 28,
    styleId: 'style-academic',
    updatedAt: '3 дні тому',
    cards: PHYSICS_CARDS.slice(0, 5),
  },
  {
    id: 'deck-physics-em',
    parentId: 'deck-physics',
    title: 'Електродинаміка',
    cardCount: 51,
    styleId: 'style-academic',
    updatedAt: 'Тиждень тому',
    cards: PHYSICS_CARDS.slice(5, 13),
  },
  {
    id: 'deck-english',
    parentId: null,
    title: 'English C1 · Technical',
    cardCount: 84,
    styleId: 'style-minimal',
    updatedAt: '2 тижні тому',
    cards: [
      {
        id: 'en-1',
        fieldNames: ['Питання', 'Відповідь'],
        values: {
          Питання: 'Idempotency (in distributed systems)',
          Відповідь:
            'Властивість операції давати однаковий результат при одноразовому та багаторазовому повторенні з тими самими параметрами.',
        },
      },
      {
        id: 'en-2',
        fieldNames: ['Питання', 'Відповідь'],
        values: {
          Питання: 'Graceful degradation',
          Відповідь:
            'Здатність системи продовжувати роботу з обмеженою функціональністю при відмові окремих компонентів.',
        },
      },
    ],
  },
];

export const INITIAL_CHATS: ChatSession[] = [
  {
    id: 'chat-1',
    title: 'Проаналізуй прикріплений документ',
    updatedAt: 'Сьогодні, 14:18',
    messages: [
      {
        id: 'm-1',
        role: 'user',
        text: 'Проаналізуй прикріплений конспект до заліку з фізики та зроби 15 точних карток для Anki з ключовими формулами та означеннями.',
        attachmentName: 'konspekt_fizyka_zalik.pdf (2.4 МБ)',
        timestamp: '14:18',
      },
      {
        id: 'm-2',
        role: 'assistant',
        text: 'Підготував 15 карток за розділами похибок вимірювань, механіки твердого тіла, СТВ, електродинаміки, термодинаміки та квантової фізики. Натисни на будь-яку картку, щоб перевернути її прямо тут, або відкрий повний перегляд.',
        timestamp: '14:18',
        modelUsed: 'gemini-3.8-flash',
        cards: PHYSICS_CARDS,
      },
    ],
  },
  {
    id: 'chat-2',
    title: 'НПЗІБ · Лекція 4 (Огляд термінів)',
    updatedAt: 'Вчора, 19:42',
    messages: [
      {
        id: 'm-3',
        role: 'user',
        text: 'Стисни основні відмінності між OAuth 2.0, OIDC та SAML у формат карток.',
        timestamp: '19:42',
      },
      {
        id: 'm-4',
        role: 'assistant',
        text: 'Зібрав короткий набір карток із чітким розмежуванням протоколів авторизації та автентифікації.',
        timestamp: '19:42',
        modelUsed: 'gemini-3.5-flash-lite',
        cards: [
          {
            id: 'auth-1',
            fieldNames: ['Питання', 'Відповідь'],
            values: {
              Питання: 'Головна різниця між OAuth 2.0 та OpenID Connect (OIDC)?',
              Відповідь:
                'OAuth 2.0 відповідає за делегування доступу (авторизацію), а OIDC — це шар поверх OAuth 2.0 для автентифікації користувача через ID Token.',
            },
          },
          {
            id: 'auth-2',
            fieldNames: ['Питання', 'Відповідь'],
            values: {
              Питання: 'Який формат повідомлень використовує SAML 2.0?',
              Відповідь:
                'XML-твердження (Assertions), підписані цифровим підписом; найчастіше використовується у корпоративному SSO.',
            },
          },
        ],
      },
    ],
  },
  {
    id: 'chat-3',
    title: 'Електродинаміка · рівняння Максвелла',
    updatedAt: '3 дні тому',
    messages: [
      {
        id: 'm-5',
        role: 'user',
        text: 'Виділи 4 базові рівняння Максвелла в інтегральній формі та короткий фізичний зміст кожного.',
        timestamp: '11:05',
      },
      {
        id: 'm-6',
        role: 'assistant',
        text: 'Сформував компактні картки за рівняннями Максвелла з акцентом на інтегральну форму.',
        timestamp: '11:05',
        modelUsed: 'gemini-3.8-flash',
        cards: PHYSICS_CARDS.slice(6, 10),
      },
    ],
  },
  {
    id: 'chat-4',
    title: 'English C1 · System Design vocabulary',
    updatedAt: 'Тиждень тому',
    messages: [
      {
        id: 'm-7',
        role: 'user',
        text: 'Зроби картки на ключові терміни розподілених систем англійською з точним поясненням українською.',
        timestamp: '21:14',
      },
      {
        id: 'm-8',
        role: 'assistant',
        text: 'Підготував базовий набір термінів для технічних співбесід.',
        timestamp: '21:14',
        modelUsed: 'gemini-3.5-flash-lite',
        cards: [
          {
            id: 'sd-1',
            fieldNames: ['Питання', 'Відповідь'],
            values: {
              Питання: 'Backpressure',
              Відповідь:
                'Механізм стримування потоку даних, коли споживач не встигає обробляти події зі швидкістю продюсера.',
            },
          },
          {
            id: 'sd-2',
            fieldNames: ['Питання', 'Відповідь'],
            values: {
              Питання: 'Eventual consistency',
              Відповідь:
                'Модель узгодженості, за якої всі репліки даних з часом приходять до однакового стану за відсутності нових оновлень.',
            },
          },
        ],
      },
    ],
  },
];

export const MODEL_CHAIN_DEMO: ModelChainEntry[] = [
  { id: 'm1', name: 'gemini-flash-lite-latest', tier: 'Primary · Fast', state: 'skipped', latencyMs: 410 },
  { id: 'm2', name: 'gemini-3.5-flash-lite', tier: 'Fallback 1', state: 'skipped', latencyMs: 620 },
  { id: 'm3', name: 'gemini-3.1-flash-lite', tier: 'Fallback 2', state: 'ready' },
  { id: 'm4', name: 'gemini-3.8-flash', tier: 'Fallback 3 · Balanced', state: 'active', latencyMs: 1480 },
  { id: 'm5', name: 'gemini-3.6-flash', tier: 'Fallback 4', state: 'ready' },
  { id: 'm6', name: 'gemini-4-hydrogen', tier: 'Fallback 5 · Reserve', state: 'ready' },
];

export const PROCESS_EVENTS_DEMO: ProcessEvent[] = [
  { id: 'e1', time: '14:18:02', message: 'Отримано PDF konspekt_fizyka_zalik.pdf (2.4 МБ)', level: 'info' },
  { id: 'e2', time: '14:18:03', message: 'gemini-flash-lite-latest: квота тимчасово зайнята, перехід далі', level: 'warn' },
  { id: 'e3', time: '14:18:05', message: 'Успішна відповідь від gemini-3.8-flash (1.48 с)', level: 'success' },
  { id: 'e4', time: '14:18:05', message: 'JSON та LaTeX-формули перевірено: згенеровано 15 карток', level: 'success' },
];
