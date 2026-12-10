import { ArrowLeft, FileText, ShieldCheck, X } from 'lucide-react';
import { useI18n } from '../lib/i18n';
import { LanguageSwitcher } from './LanguageSwitcher';

export type LegalDocType = 'privacy' | 'terms';

interface LegalModalProps {
  doc: LegalDocType | null;
  mode?: 'modal' | 'page';
  onChangeDoc: (doc: LegalDocType) => void;
  onClose: () => void;
}

interface LegalSection {
  title: string;
  paragraphs: string[];
  bullets?: string[];
}

const PRIVACY_SECTIONS_UK: LegalSection[] = [
  {
    title: '1. Загальні положення',
    paragraphs: [
      'Ця Політика конфіденційності описує, як веб-застосунок і Telegram-бот Anki AI Workspace («Сервіс») збирають, використовують, зберігають і захищають ваші персональні дані.',
      'Користуючись Сервісом, створюючи акаунт або оформлюючи підписку, ви погоджуєтеся з умовами обробки даних, викладеними в цьому документі.',
    ],
  },
  {
    title: '2. Які дані ми збираємо',
    paragraphs: [
      'Ми збираємо лише ті дані, які необхідні для роботи робочого простору карток Anki, синхронізації між пристроями та керування підписками:',
    ],
    bullets: [
      'Дані акаунта (через Supabase Auth): електронна пошта, відображуване імʼя (за бажанням) та унікальний ідентифікатор користувача.',
      'Контент користувача: створені або імпортовані колоди, картки, нотатки, CSS-стилі, фонові зображення стилів, а також текстові запити й файли (PDF, зображення), які ви завантажуєте для генерації карток.',
      'Локальне сховище браузера (localStorage): історія чатів у робочому просторі, обрана тема оформлення, мова інтерфейсу та токен поточної сесії.',
      'Платіжні метадані: при оплаті через Patreon або Telegram Stars ми зберігаємо лише привʼязку зовнішнього ідентифікатора (Patreon ID або Telegram User ID), статус підписки, дати періоду та ID транзакцій. Номери банківських карток Сервісом не збираються й не зберігаються.',
      'Технічні журнали: базові HTTP-логи (метод запиту, шлях, час відповіді, request ID) для діагностики збоїв і захисту від зловживань (rate limiting).',
    ],
  },
  {
    title: '3. Сторонні сервіси та AI-провайдери',
    paragraphs: [
      'Для надання функціоналу Сервіс передає частину даних надійним стороннім обробникам відповідно до їхніх політик конфіденційності:',
    ],
    bullets: [
      'Supabase — автентифікація користувачів і хмарне зберігання колод, карток і стилів у PostgreSQL.',
      'AI-провайдери (Google Gemini, Groq, OpenRouter) — ваші текстові підказки та завантажені файли (PDF/зображення) надсилаються обраній моделі виключно для генерації чи редагування карток і стилів.',
      'Patreon та Telegram (Telegram Stars) — обробка платежів і перевірка статусу Pro-підписки.',
      'Render / GitHub Pages — хостинг серверної та статичної частини веб-застосунку.',
    ],
  },
  {
    title: '4. Зберігання даних і локальний кеш',
    paragraphs: [
      'Ваші колоди, картки та стилі зберігаються у базі даних доти, доки ви самі їх не видалите або не звернетеся із запитом на видалення акаунта.',
      'Завантажені файли (PDF/зображення) обробляються в оперативній памʼяті під час AI-генерації й не публікуються у відкритому доступі. Історія чатів зберігається локально у вашому браузері й може бути очищена в будь-який момент у налаштуваннях.',
      'Ми не продаємо персональні дані та не передаємо їх рекламним мережам.',
    ],
  },
  {
    title: '5. Ваші права та керування даними',
    paragraphs: [
      'Ви маєте повний контроль над власними даними в Anki AI Workspace:',
    ],
    bullets: [
      'Експорт даних: ви можете завантажити всі колоди у форматі .apkg або створити повну JSON-резервну копію в розділі «Налаштування → Дані та експорт».',
      'Очищення кешу: ви можете видалити локальну історію чатів у розділі «Налаштування → Дані та експорт».',
      'Керування підпискою: автопродовження Patreon або Telegram Stars можна скасувати будь-коли без прихованих штрафів.',
      'Видалення акаунта й даних: ви можете подати запит на повне видалення облікового запису та повʼязаних даних через команду /paysupport у Telegram-боті або контакт підтримки.',
    ],
  },
  {
    title: '6. Контакти та оновлення політики',
    paragraphs: [
      'З усіх питань щодо конфіденційності, обробки персональних даних або видалення акаунта звертайтеся через команду /paysupport в офіційному Telegram-боті Anki AI Workspace.',
      'Ми можемо періодично оновлювати цю Політику. Актуальна версія завжди доступна за адресою /privacy.',
    ],
  },
];

const PRIVACY_SECTIONS_EN: LegalSection[] = [
  {
    title: '1. Overview',
    paragraphs: [
      'This Privacy Policy explains how the Anki AI Workspace web application and Telegram bot ("Service") collect, process, store, and protect your personal information.',
      'By accessing the Service, creating an account, or subscribing to Pro, you agree to the data practices described below.',
    ],
  },
  {
    title: '2. Information We Collect',
    paragraphs: [
      'We collect only the information required to operate your Anki workspace, sync your decks across devices, and manage subscriptions:',
    ],
    bullets: [
      'Account data (via Supabase Auth): your email address, optional display name, and unique user identifier.',
      'User content: decks, flashcards, notes, custom CSS styles, style background images, as well as prompts and uploaded files (PDFs, images) submitted for card generation.',
      'Browser local storage (localStorage): chat history in the workspace, selected theme, interface language, and active session tokens.',
      'Billing metadata: for Patreon or Telegram Stars subscriptions, we store only provider account links (Patreon ID or Telegram User ID), subscription status, billing period dates, and transaction identifiers. We never collect or store bank card numbers.',
      'Operational logs: basic request metadata (HTTP method, path, response time, request ID) for reliability monitoring and abuse/rate-limit protection.',
    ],
  },
  {
    title: '3. Third-Party Processors & AI Providers',
    paragraphs: [
      'To deliver core functionality, specific data is processed by trusted third-party infrastructure providers:',
    ],
    bullets: [
      'Supabase — user authentication and PostgreSQL cloud storage for your decks, notes, and styles.',
      'AI model providers (Google Gemini, Groq, OpenRouter) — prompts and uploaded study materials (PDFs/images) are sent to the selected model solely to generate or edit flashcards and styles.',
      'Patreon & Telegram (Telegram Stars) — subscription checkout and membership verification.',
      'Render / GitHub Pages — backend API hosting and static web frontend delivery.',
    ],
  },
  {
    title: '4. Data Retention & Local Cache',
    paragraphs: [
      'Your saved decks, cards, and styles remain stored in our database until you delete them or request account deletion.',
      'Uploaded files (PDFs and images) are processed transiently during generation and are never made publicly accessible. Chat conversations are stored locally in your browser and can be cleared anytime from Settings.',
      'We never sell your personal data or share it with advertising brokers.',
    ],
  },
  {
    title: '5. Your Rights & Controls',
    paragraphs: [
      'You retain control over your workspace data:',
    ],
    bullets: [
      'Data portability: export any deck to .apkg or download a full JSON backup under Settings → Data & Export.',
      'Cache removal: clear locally stored chat drafts anytime under Settings → Data & Export.',
      'Subscription control: cancel Patreon or Telegram Stars auto-renewal at any time; access continues until the end of the paid period.',
      'Account & data deletion: request complete deletion of your account and associated records via the /paysupport command in the official Telegram bot or support contact.',
    ],
  },
  {
    title: '6. Contact & Policy Updates',
    paragraphs: [
      'For privacy questions, data access requests, or account deletion, reach out via /paysupport in the official Anki AI Workspace Telegram bot.',
      'We may update this Privacy Policy from time to time. The latest version is always published at /privacy.',
    ],
  },
];

const TERMS_SECTIONS_UK: LegalSection[] = [
  {
    title: '1. Прийняття умов',
    paragraphs: [
      'Використовуючи веб-застосунок або Telegram-бот Anki AI Workspace («Сервіс»), ви погоджуєтеся дотримуватися цих Умов використання. Якщо ви не погоджуєтеся з будь-яким пунктом, припиніть використання Сервісу.',
    ],
  },
  {
    title: '2. Опис сервісу та акаунт',
    paragraphs: [
      'Anki AI Workspace надає інструменти для створення, редагування, стилізації та експорту навчальних карток у форматі Anki (.apkg) за допомогою AI-моделей.',
      'Ви відповідаєте за збереження конфіденційності даних для входу у свій акаунт і за всі дії, виконані під вашим обліковим записом.',
    ],
  },
  {
    title: '3. Тарифи Free та Pro і ліміти використання',
    paragraphs: [
      'Сервіс пропонує безкоштовний тариф Free та платний тариф Pro з розширеними квотами:',
    ],
    bullets: [
      'Free: 30 AI-генерацій на місяць (до 10 на добу), завантаження файлів до 8 МБ, необмежена кількість колод, карток та експортів у .apkg.',
      'Pro: 500 AI-генерацій на місяць (до 50 на добу), завантаження файлів до 25 МБ.',
      'Забороняється обходити ліміти автоматизованим скрапінгом, масовою реєстрацією фейкових акаунтів або використанням API поза межами штатного інтерфейсу.',
    ],
  },
  {
    title: '4. Оплата, автопродовження, скасування та повернення',
    paragraphs: [
      'Підписку Pro можна оформити через Patreon або Telegram Stars (XTR):',
    ],
    bullets: [
      'Цикл оплати: підписка Telegram Stars коштує 250 Stars (або актуальну суму, зазначену в інвойсі) за кожні 30 днів та подовжується автоматично до скасування. Підписка Patreon діє за правилами обраного рівня членства (місяць або рік).',
      'Скасування: ви можете вимкнути автопродовження будь-коли в розділі «Налаштування → Підписка» або безпосередньо в налаштуваннях підписок Telegram / Patreon. Доступ до Pro зберігається до кінця оплаченого періоду.',
      'Повернення коштів: у разі технічних збоїв оплати, подвійного списання або спірних транзакцій Telegram Stars зверніться через команду /paysupport у Telegram-боті з email акаунта та ID транзакції.',
    ],
  },
  {
    title: '5. Контент користувача та обмеження AI',
    paragraphs: [
      'Усі створені вами колоди, картки та стилі належать вам. Ви підтверджуєте, що маєте законні права на матеріали (тексти, PDF, зображення), які завантажуєте для обробки.',
      'Картки та пояснення генеруються моделями штучного інтелекту й можуть містити неточності. Завжди перевіряйте факти, формули та медичну або юридичну інформацію перед навчанням і складанням іспитів.',
    ],
  },
  {
    title: '6. Доступність сервісу та відповідальність',
    paragraphs: [
      'Сервіс надається за принципом «як є» (as is). Оскільки генерація залежить від зовнішніх безкоштовних і хмарних AI-провайдерів (Google Gemini, Groq, OpenRouter), можливі тимчасові затримки або перемикання між резервними моделями.',
      'У межах, дозволених законом, адміністрація Сервісу не несе відповідальності за непрямі збитки, втрату даних через локальне очищення браузера або перебої сторонніх API.',
    ],
  },
  {
    title: '7. Зміни до умов',
    paragraphs: [
      'Ми можемо оновлювати ці Умови використання у міру розвитку продукту. Продовження користування Сервісом після оновлення означає прийняття актуальної редакції умов на сторінці /terms.',
    ],
  },
];

const TERMS_SECTIONS_EN: LegalSection[] = [
  {
    title: '1. Acceptance of Terms',
    paragraphs: [
      'By accessing or using the Anki AI Workspace web application or Telegram bot ("Service"), you agree to be bound by these Terms of Service. If you do not agree, please discontinue use of the Service.',
    ],
  },
  {
    title: '2. Service Description & Accounts',
    paragraphs: [
      'Anki AI Workspace provides AI-assisted tools for generating, editing, styling, and exporting Anki flashcard decks (.apkg).',
      'You are responsible for safeguarding your account credentials and for all activity conducted under your account.',
    ],
  },
  {
    title: '3. Free & Pro Plans and Fair Use',
    paragraphs: [
      'The Service offers a Free tier and a paid Pro subscription with expanded quotas:',
    ],
    bullets: [
      'Free: 30 AI generations per month (up to 10/day), file uploads up to 8 MB, and unlimited decks, cards, and .apkg exports.',
      'Pro: 500 AI generations per month (up to 50/day) and file uploads up to 25 MB.',
      'Abuse—including automated scraping, creating bulk accounts to bypass quotas, or unauthorized API exploitation—may result in rate limiting or account suspension.',
    ],
  },
  {
    title: '4. Billing, Auto-Renewal, Cancellation & Refunds',
    paragraphs: [
      'Pro subscriptions are available via Patreon or Telegram Stars (XTR):',
    ],
    bullets: [
      'Billing cycle: Telegram Stars Pro renews every 30 days at the rate displayed on the invoice until canceled. Patreon billing follows the monthly or yearly cycle selected on Patreon.',
      'Cancellation: you can disable auto-renewal anytime from Settings → Billing or directly in Telegram / Patreon subscription settings. Pro access remains active until the end of the current paid period.',
      'Refunds & payment support: for duplicate charges, failed activations, or Telegram Stars billing disputes, contact support via /paysupport in the Telegram bot with your account email and transaction ID.',
    ],
  },
  {
    title: '5. User Content & AI Disclaimer',
    paragraphs: [
      'You retain ownership of the decks, cards, and styles you create. You represent that you have the necessary rights to upload and process any PDFs, images, or text submitted to the Service.',
      'AI-generated flashcards and explanations may contain errors or omissions. Always verify critical facts, formulas, medical, or legal material before relying on it for exams or professional work.',
    ],
  },
  {
    title: '6. Availability & Limitation of Liability',
    paragraphs: [
      'The Service is provided on an "as is" and "as available" basis. Card generation relies on external AI providers (Google Gemini, Groq, OpenRouter), so temporary latency or automatic fallback between models may occur.',
      'To the maximum extent permitted by law, the Service operators are not liable for indirect damages, loss of locally cached browser drafts, or third-party provider outages.',
    ],
  },
  {
    title: '7. Updates to These Terms',
    paragraphs: [
      'We may update these Terms from time to time as the Service evolves. Continued use of the Service after updates take effect constitutes acceptance of the revised Terms published at /terms.',
    ],
  },
];

export function LegalModal({
  doc,
  mode = 'modal',
  onChangeDoc,
  onClose,
}: LegalModalProps) {
  const { lang, t } = useI18n();

  if (!doc) return null;

  const isPrivacy = doc === 'privacy';
  const sections = isPrivacy
    ? lang === 'en'
      ? PRIVACY_SECTIONS_EN
      : PRIVACY_SECTIONS_UK
    : lang === 'en'
      ? TERMS_SECTIONS_EN
      : TERMS_SECTIONS_UK;

  const title = isPrivacy ? t('legal.privacyPolicy') : t('legal.termsOfService');

  const content = (
    <div
      className={
        mode === 'page'
          ? 'w-full max-w-3xl mx-auto bg-white dark:bg-[#191A1D] border border-black/[0.08] dark:border-white/[0.08] rounded-2xl shadow-sm overflow-hidden flex flex-col'
          : 'w-full max-w-3xl max-h-[88dvh] flex flex-col bg-[#F9F9F7] dark:bg-[#191A1D] border border-black/[0.08] dark:border-white/[0.08] rounded-2xl shadow-2xl overflow-hidden'
      }
      onClick={(e) => e.stopPropagation()}
    >
      {/* Header */}
      <div className="px-6 py-4 border-b border-black/[0.07] dark:border-white/[0.07] flex flex-wrap items-center justify-between gap-3 shrink-0">
        <div className="flex items-center gap-2.5 min-w-0">
          <div className="w-8 h-8 rounded-xl bg-[#2563EB]/10 dark:bg-[#8AB4F8]/10 text-[#2563EB] dark:text-[#8AB4F8] flex items-center justify-center shrink-0">
            {isPrivacy ? (
              <ShieldCheck className="w-4 h-4" aria-hidden="true" />
            ) : (
              <FileText className="w-4 h-4" aria-hidden="true" />
            )}
          </div>
          <div className="min-w-0">
            <h1 className="text-base font-semibold text-[#18181B] dark:text-[#F1F3F4] truncate">
              {title}
            </h1>
            <p className="text-[11px] text-[#71717A] dark:text-[#8E929B]">
              Anki AI Workspace · {t('legal.lastUpdated')}
            </p>
          </div>
        </div>

        <div className="flex items-center gap-2">
          <LanguageSwitcher variant="compact" />
          {mode === 'modal' ? (
            <button
              type="button"
              onClick={onClose}
              aria-label={t('common.close')}
              className="p-1.5 text-[#71717A] hover:text-[#18181B] dark:hover:text-white rounded-lg hover:bg-black/[0.05] dark:hover:bg-white/[0.07] transition-colors"
            >
              <X className="w-4 h-4" aria-hidden="true" />
            </button>
          ) : (
            <button
              type="button"
              onClick={onClose}
              className="inline-flex items-center gap-1.5 px-3 py-1.5 text-xs font-medium text-[#18181B] dark:text-[#E8EAED] bg-black/[0.05] dark:bg-white/[0.08] hover:bg-black/[0.09] dark:hover:bg-white/[0.12] rounded-xl transition-colors"
            >
              <ArrowLeft className="w-3.5 h-3.5" aria-hidden="true" />
              <span>{t('legal.backToApp')}</span>
            </button>
          )}
        </div>
      </div>

      {/* Document switcher */}
      <div className="px-6 py-2.5 border-b border-black/[0.06] dark:border-white/[0.06] flex items-center gap-2 bg-black/[0.015] dark:bg-white/[0.015] shrink-0">
        <button
          type="button"
          onClick={() => onChangeDoc('privacy')}
          className={`px-3 py-1.5 text-xs font-medium rounded-lg transition-colors ${
            isPrivacy
              ? 'bg-[#18181B] dark:bg-[#E8EAED] text-white dark:text-[#131314]'
              : 'text-[#52525B] dark:text-[#9AA0A6] hover:bg-black/[0.05] dark:hover:bg-white/[0.06]'
          }`}
        >
          {t('legal.privacyPolicy')}
        </button>
        <button
          type="button"
          onClick={() => onChangeDoc('terms')}
          className={`px-3 py-1.5 text-xs font-medium rounded-lg transition-colors ${
            !isPrivacy
              ? 'bg-[#18181B] dark:bg-[#E8EAED] text-white dark:text-[#131314]'
              : 'text-[#52525B] dark:text-[#9AA0A6] hover:bg-black/[0.05] dark:hover:bg-white/[0.06]'
          }`}
        >
          {t('legal.termsOfService')}
        </button>
      </div>

      {/* Document body */}
      <div
        className={
          mode === 'modal'
            ? 'flex-1 overflow-y-auto overscroll-contain px-6 py-5 space-y-5'
            : 'px-6 py-6 space-y-6'
        }
      >
        {sections.map((section) => (
          <section key={section.title} className="space-y-2">
            <h2 className="text-sm font-semibold text-[#18181B] dark:text-[#F1F3F4]">
              {section.title}
            </h2>
            {section.paragraphs.map((p, idx) => (
              <p
                key={idx}
                className="text-xs sm:text-[13px] leading-relaxed text-[#3F3F46] dark:text-[#B4B9C2]"
              >
                {p}
              </p>
            ))}
            {section.bullets && (
              <ul className="list-disc pl-5 space-y-1.5 text-xs sm:text-[13px] leading-relaxed text-[#3F3F46] dark:text-[#B4B9C2]">
                {section.bullets.map((item, idx) => (
                  <li key={idx}>{item}</li>
                ))}
              </ul>
            )}
          </section>
        ))}
      </div>
    </div>
  );

  if (mode === 'page') {
    return (
      <div className="min-h-[100dvh] w-full overflow-y-auto bg-[#F9F9F7] dark:bg-[#131314] text-[#18181B] dark:text-[#E8EAED] px-4 py-6 sm:py-10">
        {content}
      </div>
    );
  }

  return (
    <div
      className="fixed inset-0 z-50 flex items-center justify-center p-4 bg-black/55 backdrop-blur-xs"
      onClick={onClose}
    >
      {content}
    </div>
  );
}
