"""Детермінований AI-редактор Anki-стилів із точковими патчами, SVG-кодуванням та авто-retry."""

import base64
import json
import os
import re
from collections.abc import Awaitable, Callable
from typing import Any
from urllib.parse import unquote

from services.css import build_card_templates
from services.json_repair import repair_json
from services.style_media import generate_style_background_image

ENABLE_AI_IMAGE_GEN = os.getenv("ENABLE_AI_IMAGE_GEN", "false").strip().lower() in (
    "1",
    "true",
    "yes",
)

STYLE_SYSTEM_PROMPT = """ТИ — провідний UI-дизайнер і експерт з Anki CSS та HTML-оболонок карток.
Твоє єдине завдання — створювати або редагувати стиль Anki-карток (CSS, front_html, back_html) за запитом користувача.

ОБОЛОНКИ СТИЛЮ (`front_html` / `back_html`) І СЛОТ `{{CONTENT}}`:
- Стиль застосовується до БУДЬ-ЯКОЇ колоди з будь-якою кількістю та назвами полів.
- `front_html` — зовнішня HTML-оболонка лицьової сторони зі слотом `{{CONTENT}}` (напр., `<div class="petals-container">...</div><div class="card-container">{{CONTENT}}</div>`), куди підставляється згенерований HTML полів колоди.
- `back_html` — оболонка зворотної сторони зі слотом `{{CONTENT}}` (або `{{FRONT_SIDE}}` + `{{BACK_CONTENT}}`), куди підставляються всі реальні поля колоди.
- ЗАБОРОНЕНО дублювати назву поля у `back_html`: не вставляй статичний бейдж «Відповідь» (напр. `<div class="jp-badge ...">⛩️ Відповідь</div>`) у `back_html`, оскільки нижче в `{{CONTENT}}` уже автоматично рендериться `.anki-field-name` **лише для зворотних полів (починаючи з 2-го поля)**. Стилізуй напряму `.anki-field-name` (напр., через `.anki-field-name::before { content: "⛩️ "; }` або пігулку/бейдж).
- DOM-СТРУКТУРА ПОЛІВ УСЕРЕДИНІ `{{CONTENT}}` (ОБОВ'ЯЗКОВО ВРАХОВУЙ):
  - **1-ше поле (Питання / лицьова сторона)**: `<div class="anki-question anki-field-1" data-field="Питання">{{Питання}}</div>` — тут **НЕМАЄ** дочірнього `.anki-field-name` або `.label`! Селектори `.anki-question .anki-field-name`, `.anki-field-1 .anki-field-name`, `[data-field*="Питання"] .anki-field-name` — **МЕРТВІ** і ніколи не спрацюють.
  - Щоб додати іконку, емодзі (напр., `🌸`), кружечок чи бейдж зверху над полем питання, використовуй `.anki-question::before` (або `.anki-field-1::before`) з `content: "🌸"; display: flex; align-items: center; justify-content: center; margin: 0 auto 12px;` АБО додавай декоративний елемент у `front_html` / `back_html` перед `{{CONTENT}}` / `{{FRONT_SIDE}}`. Якщо в поточному CSS уже є мертвий селектор `[data-field*="Питання"] .anki-field-name` (чи `.anki-question .anki-field-name`), заміни його на `.anki-question::before`!
  - **Зворотні поля (2-ге та наступні, напр. «Відповідь»)**: `<div class="anki-field anki-field-2" data-field="Відповідь"><div class="anki-field-name label">Відповідь</div><div class="anki-field-value content">{{Відповідь}}</div></div>` — тут `.anki-field-name` є, стилізуй його напряму.
- ЗАБОРОНЕНО придумувати CSS-класи для фонових SVG, пелюсток або контейнерів (`.jp-bg-svg`, `.petals-container`, `.card-container` тощо), якщо відповідних HTML-елементів (`<div class="petals-container">`, `<div class="card-container">`) НЕМАЄ у `front_html` / `back_html`!

РЕЖИМИ РОБОТИ (`action`):
1. ДРІБНІ ПРАВКИ (`"action": "patch_style"`):
   - Для точкових запитів («зміни колір тексту», «збільш шрифт», «прибери рамку», «додай тінь») використовуй `css_patches`, `front_html_patches`, `back_html_patches` (або `qfmt_patches`, `afmt_patches` якщо оболонка не використовується).
   - Кожен патч: `{"search": "точний фрагмент існуючого коду", "replace": "новий фрагмент"}` — рядок `search` ПОВИНЕН буква-в-буку збігатися з кодом!
   - НЕ переписуй увесь CSS при дрібній правці. Зберігай `@keyframes`, `@import`, анімації та `{{CONTENT}}`.
2. ПОВНА ЗМІНА ТЕМИ / РЕДИЗАЙН (`"action": "redesign_style"`):
   - Коли користувач просить повністю змінити тему або стиль («перероби в японському стилі», «зроби космічний/неон/паперовий дизайн», «новий фон з сакурою і пагодою») — повертай `"action": "redesign_style"` і заповнюй `"full_style": {"name": "...", "css": "...", "front_html": "...", "back_html": "..."}`!
   - Генеруй НОВИЙ, чистий, цілісний CSS і охайні HTML-оболонки `front_html` / `back_html` з обов'язковим слотом `{{CONTENT}}` (і реальними `<svg>` / декоративними елементами прямо в HTML), БЕЗ наліплювання латок на старі зламані `::before` / `::after` блоки.
3. НОВИЙ СТИЛЬ З НУЛЯ (`"action": "create_style"`): коли користувач явно просить створити окремий новий стиль.
4. ЛИШЕ ВІДПОВІДЬ (`"action": "answer_only"`): коли користувач ставить запитання без змін.

ТИПОГРАФІКА ТА ШРИФТИ (ОБОВ'ЯЗКОВО):
- Для кирилиці та латиниці ЗАВЖДИ став системні/UI шрифти (`"Segoe UI", "Inter", "Manrope", system-ui, -apple-system, sans-serif`) ПЕРЕД азійськими (`"Hiragino Sans"`, `"Yu Gothic"`, `"Yu Gothic Medium"`, `"Meiryo"`), щоб Windows Anki ніколи не розтягував український текст японськими метриками!

ФОНОВІ ІЛЮСТРАЦІЇ ТА ВЕКТОР:
5. CSS-ДИЗАЙН ЗАМІСТЬ ПРИМІТИВНИХ SVG-ПЕЙЗАЖІВ:
   - НЕ використовуй `"image_prompt"` або `{{BG_IMAGE_URL}}` — фонові зображення не генеруються через AI.
   - ЗАБОРОНЕНО малювати складні пейзажі, гори, дерева чи будинки примітивними фігурами (`<circle>`, трикутниками, палками) у `<svg>`.
   - Для атмосферних тем (японська, кіберпанк, академічна, мінімалізм тощо) роби ставку на якісну типографіку, багатошарові CSS-градієнти (`linear-gradient`), мʼяке світло (`radial-gradient`), скло (`backdrop-filter`), витончені рамки, CSS-патерни та акуратні геометричні/лінійні SVG-розділювачі (`hr#answer`).
   - Якщо в поточному CSS стилю вже є завантажений користувачем локальний фон (`/api/style-media/...`), **ОБОВʼЯЗКОВО збережи** це правило `url("/api/style-media/...")` у CSS, не видаляючи його без явного прохання користувача.
6. ДЕКОРАТИВНИЙ ВЕКТОР (лише дрібні акценти):
   - Ручний inline `<svg>` або `url("data:image/svg+xml,...")` дозволений **лише** для дрібних декоративних ліній/дівайдерів (`hr#answer`) або чисто мінімалістичних геометричних акцентів.
   - КАТЕГОРИЧНО ЗАБОРОНЕНО дрібні повторювані тайли або обрізані на 35% ширини блоки!
7. СУВОРА ЗАБОРОНА ЗОВНІШНІХ URL:
   - КАТЕГОРИЧНО ЗАБОРОНЕНО будь-які `http://` або `https://` у `url(...)` чи `<img src=...>`.
8. Z-ІЄРАРХІЯ ТА СМАК ДИЗАЙНУ:
   - Контент картки (`.card-container`, `.card-content`, `#qa`, `.anki-question`, `.anki-field`): `position: relative; z-index: 2;`.
   - ЗАБОРОНЕНО нагромадження однакових емодзі по обидва боки заголовка (напр. `🌸 Заголовок 🌸`).
   - Вимагається цілісна палітра, чиста типографіка, чіткий контраст тексту й фону (напівпрозора підкладка `backdrop-filter` або dark-overlay під текстом).

ФОРМАТ ВІДПОВІДІ (тільки JSON):
{
  "action": "patch_style" | "redesign_style" | "create_style" | "answer_only",
  "reply": "Короткий опис внесених змін українською",
  "image_prompt": null,
  "css_patches": [],
  "front_html_patches": [],
  "back_html_patches": [],
  "full_style": null
}"""

_PLACEHOLDER_RE = re.compile(r"\{\{([#^/]?)(?:[a-zA-Z0-9_]+:)?([^{}]+?)\}\}")
_CSS_SVG_DATA_URI_RE = re.compile(
    r"""url\(\s*(['"]?)(data:image/svg\+xml[^)]*?)\1\s*\)""",
    re.IGNORECASE | re.DOTALL,
)
_EXTERNAL_URL_RE = re.compile(
    r"""(?:url\(\s*['"]?|@import\s+['"]|<(?:img|image|source|iframe|embed)\b[^>]*?\b(?:src|href)\s*=\s*['"]?)(?:(https?://[^\s)'"<>]+)|(//[^\s)'"<>]+))""",
    re.IGNORECASE,
)


def extract_template_fields(template: str) -> set[str]:
    """Повертає множину імен полів {{Field}}, використаних у шаблоні."""
    fields: set[str] = set()
    for _prefix, raw_name in _PLACEHOLDER_RE.findall(template or ""):
        name = raw_name.strip()
        if not name or name.lower() == "frontside":
            continue
        fields.add(name)
    return fields


_DECORATIVE_CLASS_RE = re.compile(
    r"\.([a-zA-Z_-]*(?:bg-svg|petals?-container|petal\b|card-container|hud-container|jp-divider|sakura|particle|overlay)[a-zA-Z0-9_-]*)"
)


def validate_style_shells(front_html: str, back_html: str, css: str) -> tuple[bool, str]:
    """Перевіряє, що front_html/back_html містять {{CONTENT}} і не мають декоративних класів-привидів у CSS."""
    f = (front_html or "").strip()
    b = (back_html or "").strip()
    if f and "{{CONTENT}}" not in f:
        return False, "front_html повинен містити слот {{CONTENT}}"
    if b and "{{CONTENT}}" not in b and "{{BACK_CONTENT}}" not in b:
        return False, "back_html повинен містити слот {{CONTENT}} або {{BACK_CONTENT}}"

    combined_html = f"{f}\n{b}"
    if combined_html.strip():
        missing_classes = []
        for cls in sorted(set(_DECORATIVE_CLASS_RE.findall(css or ""))):
            if cls not in combined_html:
                missing_classes.append(f".{cls}")
        if missing_classes:
            return (
                False,
                "Декоративні класи з CSS відсутні у front_html/back_html: "
                + ", ".join(missing_classes[:5]),
            )
    return True, ""


def validate_template_placeholders(
    original_qfmt: str,
    original_afmt: str,
    new_qfmt: str,
    new_afmt: str,
    allowed_fields: list[str] | None = None,
) -> tuple[bool, str]:
    """Перевіряє, що всі {{Field}} плейсхолдери збережено після патчу."""
    orig_fields = extract_template_fields(original_qfmt) | extract_template_fields(original_afmt)
    if allowed_fields:
        orig_fields &= {f.strip() for f in allowed_fields if f and f.strip()}
    new_fields = extract_template_fields(new_qfmt) | extract_template_fields(new_afmt)
    missing = sorted(orig_fields - new_fields)
    if missing:
        return False, f"Втрачено обов'язкові поля шаблону: {', '.join(missing)}"
    return True, ""


def encode_css_svg_data_uris(css: str) -> str:
    """Кодує незакодовані `data:image/svg+xml,...` у CSS в безпечний base64, щоб `#` та лапки не ламали CSS."""
    if not css or "data:image/svg+xml" not in css.lower():
        return css

    def _replace(match: re.Match[str]) -> str:
        raw_uri = match.group(2).strip()
        lower = raw_uri.lower()
        if ";base64," in lower:
            return f'url("{raw_uri}")'

        comma_idx = raw_uri.find(",")
        if comma_idx == -1:
            return match.group(0)

        payload = raw_uri[comma_idx + 1 :].strip()
        if "%" in payload:
            payload = unquote(payload)
        if "<svg" not in payload.lower():
            return match.group(0)

        b64 = base64.b64encode(payload.encode("utf-8")).decode("ascii")
        return f'url("data:image/svg+xml;base64,{b64}")'

    return _CSS_SVG_DATA_URI_RE.sub(_replace, css)


def find_external_urls(text: str) -> list[str]:
    """Знаходить заборонені зовнішні http(s) або protocol-relative // URL (ігноруючи Google Fonts @import)."""
    if not text:
        return []
    # Дозволяємо лише @import Google Fonts, щоб не ламати наявні шрифти стилів
    cleaned = re.sub(
        r"""@import\s+(?:url\(\s*['"]?|['"])https?://fonts\.(?:googleapis|gstatic)\.com/[^)'"\s;]+['"]?\)?\s*;?""",
        "",
        text,
        flags=re.IGNORECASE,
    )
    return [(m.group(1) or m.group(2)) for m in _EXTERNAL_URL_RE.finditer(cleaned) if (m.group(1) or m.group(2))]


_CSS_COMMENT_RE = re.compile(r"/\*[\s\S]*?\*/")
_TARGET_FIELD_LABEL_RE = re.compile(r"(?:\s+|>\s*)\.(?:anki-field-name|label)\b")
_QUESTION_CLASS_RE = re.compile(r"(?<![.\w-])(?:\.anki-question|\.anki-field-1)\b|(?<![.\w#-])question\b")


def _extract_css_selectors(css: str) -> list[str]:
    """Витягує окремі CSS-селектори поза деклараціями `{ ... }` та `@`-заголовками."""
    cleaned = _CSS_COMMENT_RE.sub("", css or "")
    selectors: list[str] = []
    buf: list[str] = []
    block_stack: list[str] = []
    i = 0
    n = len(cleaned)

    def _in_decl() -> bool:
        return bool(block_stack and block_stack[-1] == "decl")

    while i < n:
        ch = cleaned[i]
        if ch in ('"', "'"):
            q = ch
            j = i + 1
            while j < n:
                if cleaned[j] == "\\" and j + 1 < n:
                    j += 2
                    continue
                if cleaned[j] == q:
                    j += 1
                    break
                j += 1
            if not _in_decl():
                buf.append(cleaned[i:j])
            i = j
            continue

        if ch == "{":
            header = "".join(buf).strip()
            buf.clear()
            if _in_decl():
                block_stack.append("decl")
            elif header.startswith("@"):
                if re.match(
                    r"^@(?:media|supports|container|layer|document|scope)\b",
                    header,
                    re.IGNORECASE,
                ):
                    block_stack.append("at")
                else:
                    block_stack.append("decl")
            else:
                block_stack.append("decl")
                if header:
                    for part in header.split(","):
                        sel = " ".join(part.split())
                        if sel:
                            selectors.append(sel)
            i += 1
            continue

        if ch == "}":
            buf.clear()
            if block_stack:
                block_stack.pop()
            i += 1
            continue

        if ch == ";" and not _in_decl():
            buf.clear()
            i += 1
            continue

        if not _in_decl():
            buf.append(ch)
        i += 1

    return selectors


def _selector_targets_first_field_label(selector: str, first_field: str) -> bool:
    """Перевіряє, чи шукає селектор `.anki-field-name`/`.label` усередині 1-го поля питання."""
    m_label = _TARGET_FIELD_LABEL_RE.search(selector)
    if not m_label:
        return False
    prefix = selector[: m_label.start()]
    if _QUESTION_CLASS_RE.search(prefix):
        return True
    escaped_field = re.escape((first_field or "Питання").strip())
    if escaped_field:
        attr_re = re.compile(
            rf"""\[\s*data-field\s*(?:[*^$~|]?=)\s*['"]?{escaped_field}['"]?(?:\s+[is])?\s*\]""",
            re.IGNORECASE,
        )
        if attr_re.search(prefix):
            return True
    return False


def find_dead_question_field_name_selectors(
    css: str,
    first_field: str = "Питання",
) -> list[str]:
    """Знаходить мертві селектори, що намагаються стилізувати `.anki-field-name`/`.label` поля питання."""
    if not css:
        return []
    dead: list[str] = []
    seen: set[str] = set()
    for sel in _extract_css_selectors(css):
        if _selector_targets_first_field_label(sel, first_field) and sel not in seen:
            seen.add(sel)
            dead.append(sel)
    return dead


def apply_text_patches(
    original: str,
    patches: list[dict[str, Any]] | None,
) -> tuple[str, list[str], list[str]]:
    """Детерміновано застосовує список {search, replace} до тексту.

    Повертає (оновлений_текст, застосовані_описи, незійдені_search_рядки).
    """
    current = original or ""
    applied: list[str] = []
    missing: list[str] = []

    for patch in patches or []:
        if not isinstance(patch, dict):
            continue
        search = str(patch.get("search") or "")
        replace = str(patch.get("replace") or "")
        if not search:
            continue
        if search in current:
            current = current.replace(search, replace, 1)
            applied.append(f"{search[:40]} → {replace[:40]}")
            continue

        # Fallback: нормалізація \r\n -> \n
        norm_search = search.replace("\r\n", "\n")
        norm_current = current.replace("\r\n", "\n")
        if norm_search in norm_current:
            current = norm_current.replace(norm_search, replace, 1)
            applied.append(f"{norm_search[:40]} → {replace[:40]}")
            continue

        # Fallback: гнучке зіставлення з ігноруванням пробілів/відступів
        tokens = norm_search.split()
        if len(tokens) >= 2:
            ws_pattern = r"\s+".join(re.escape(tok) for tok in tokens)
            m_ws = re.search(ws_pattern, norm_current)
            if m_ws:
                current = norm_current[: m_ws.start()] + replace + norm_current[m_ws.end() :]
                applied.append(f"{norm_search[:40]} → {replace[:40]}")
                continue

        missing.append(search)

    return current, applied, missing


def parse_style_proposal_json(raw_text: str) -> dict[str, Any] | None:
    """Витягує JSON-об'єкт пропозиції стилю з відповіді Gemini."""
    text = (raw_text or "").strip()
    if not text:
        return None
    if text.startswith("```"):
        text = re.sub(r"^```(?:json)?\s*", "", text, flags=re.IGNORECASE)
        text = re.sub(r"\s*```$", "", text)

    start = text.find("{")
    end = text.rfind("}")
    candidate = text[start : end + 1] if start != -1 and end > start else text

    for attempt in (candidate, repair_json(candidate) or ""):
        if not attempt:
            continue
        try:
            parsed = json.loads(attempt)
            if isinstance(parsed, dict) and ("action" in parsed or "css_patches" in parsed or "full_style" in parsed):
                return parsed
        except Exception:
            continue
    return None


def _build_style_prompt(
    message: str,
    style_obj: dict[str, Any],
    retry_missing: list[str] | None = None,
    retry_external_urls: list[str] | None = None,
    retry_dead_question_selectors: list[str] | None = None,
) -> str:
    style_name = style_obj.get("name") or "Стиль"
    fields = style_obj.get("fields") or ["Питання", "Відповідь"]
    first_field = str(fields[0]) if fields else "Питання"
    css = style_obj.get("css") or ""
    front_html = style_obj.get("front_html") or "{{CONTENT}}"
    back_html = style_obj.get("back_html") or "{{CONTENT}}"
    qfmt = style_obj.get("qfmt") or ""
    afmt = style_obj.get("afmt") or ""

    has_custom_shells = bool(
        (style_obj.get("front_html") or "").strip()
        and (style_obj.get("back_html") or "").strip()
        and (front_html.strip() != "{{CONTENT}}" or back_html.strip() != "{{CONTENT}}")
    )
    default_inner = build_card_templates(fields)[0]

    parts = [
        f"Запит користувача: {message}",
        f"\nПоточний стиль: «{style_name}»",
        f"Поля картки: {json.dumps(fields, ensure_ascii=False)}",
        "<<<INNER_CONTENT_DOM>>>\n"
        f"1-ше поле (без .anki-field-name): {default_inner['qfmt']}\n"
        f"Зворотна сторона (слот {{{{CONTENT}}}}): {default_inner['afmt']}\n"
        "<<<END_INNER_CONTENT_DOM>>>",
        f"<<<CURRENT_CSS>>>\n{css}\n<<<END_CURRENT_CSS>>>",
        f"<<<CURRENT_FRONT_HTML>>>\n{front_html}\n<<<END_CURRENT_FRONT_HTML>>>",
        f"<<<CURRENT_BACK_HTML>>>\n{back_html}\n<<<END_CURRENT_BACK_HTML>>>",
    ]
    if retry_missing or not has_custom_shells:
        parts.append(f"<<<CURRENT_QFMT>>>\n{qfmt}\n<<<END_CURRENT_QFMT>>>")
        parts.append(f"<<<CURRENT_AFMT>>>\n{afmt}\n<<<END_CURRENT_AFMT>>>")
    if retry_missing:
        missing_text = "\n---\n".join(retry_missing)
        parts.append(
            "\nУВАГА! Попередній патч не знайшов у коді такі точні фрагменти `search`:\n"
            f"{missing_text}\n"
            "Скопіюй `search` ТОЧНО символ-у-символ із блоків <<<CURRENT_CSS>>> / "
            "<<<CURRENT_QFMT>>> / <<<CURRENT_AFMT>>> і поверни виправлений JSON."
        )
    if retry_external_urls:
        urls_text = ", ".join(retry_external_urls[:3])
        parts.append(
            "\nУВАГА! ЗАБОРОНЕНО зовнішні посилання ("
            f"{urls_text}). Вони не працюють в Anki! "
            "Заміни їх на реальну вбудовану векторну графіку: inline `<svg>` у `qfmt`/`afmt` "
            "або `url(\"data:image/svg+xml,...\")` у CSS, і поверни виправлений JSON."
        )
    if retry_dead_question_selectors:
        dead_text = ", ".join(retry_dead_question_selectors[:3])
        parts.append(
            "\nУВАГА! МЕРТВИЙ СЕЛЕКТОР ДЛЯ ПОЛЯ ПИТАННЯ: "
            f"`{dead_text}` ніколи не спрацює, бо 1-ше поле "
            f"(`<div class=\"anki-question anki-field-1\" data-field=\"{first_field}\">`) "
            "НЕ має дочірнього `.anki-field-name` чи `.label`! "
            "Заміни цей мертвий селектор на `.anki-question::before` "
            "(наприклад, `content: \"🌸\"; display: flex; align-items: center; justify-content: center; margin: 0 auto 12px;`) "
            "або додай елемент у `front_html`/`back_html` перед `{{CONTENT}}`, і поверни виправлений JSON."
        )
    return "\n".join(parts)


async def run_style_brain(
    message: str,
    style_obj: dict[str, Any],
    ask_fn: Callable[..., Awaitable[str]],
    user_id: str | None = None,
) -> dict[str, Any]:
    """Виконує режим редагування стилю: промпт -> патчі -> (1 retry при miss/URL) -> SVG base64 -> валідація."""
    fields = list(style_obj.get("fields") or ["Питання", "Відповідь"])
    first_field = str(fields[0]) if fields else "Питання"
    default_tpls = build_card_templates(fields)
    orig_qfmt = style_obj.get("qfmt") or (default_tpls[0]["qfmt"] if default_tpls else "")
    orig_afmt = style_obj.get("afmt") or (default_tpls[0]["afmt"] if default_tpls else "")
    orig_front_html = style_obj.get("front_html") or ""
    orig_back_html = style_obj.get("back_html") or ""
    orig_css = style_obj.get("css") or ""
    style_name = style_obj.get("name") or "Стиль"
    orig_dead_q = set(find_dead_question_field_name_selectors(orig_css, first_field))

    def _active_dead_question_selectors(
        act: str,
        candidate_css: str,
        css_patches: Any,
    ) -> list[str]:
        found = find_dead_question_field_name_selectors(candidate_css, first_field)
        if not found:
            return []
        if act in ("create_style", "redesign_style"):
            return found

        active: list[str] = []
        seen_active: set[str] = set()
        for sel in found:
            if sel not in orig_dead_q:
                seen_active.add(sel)
                active.append(sel)

        for patch in css_patches or []:
            if not isinstance(patch, dict):
                continue
            search_s = str(patch.get("search") or "")
            replace_s = str(patch.get("replace") or "")
            norm_patch = " ".join(f"{search_s} {replace_s}".split())
            touched = set(
                find_dead_question_field_name_selectors(f"{search_s} {{}}", first_field)
                + find_dead_question_field_name_selectors(f"{replace_s} {{}}", first_field)
            )
            for sel in found:
                if sel not in seen_active and (sel in norm_patch or sel in touched):
                    seen_active.add(sel)
                    active.append(sel)
        return active

    working_style = {
        "name": style_name,
        "fields": fields,
        "css": orig_css,
        "front_html": orig_front_html,
        "back_html": orig_back_html,
        "qfmt": orig_qfmt,
        "afmt": orig_afmt,
    }

    raw_reply = await ask_fn(
        prompt_text=_build_style_prompt(message, working_style),
        history_list=[],
        file_bytes=None,
        mime_type=None,
        brain_mode="style",
        system_instruction_override=STYLE_SYSTEM_PROMPT,
        user_id=user_id,
    )
    parsed = parse_style_proposal_json(raw_reply)
    if not parsed:
        return {"reply": raw_reply, "style_proposal": None}

    def _evaluate(p: dict[str, Any]) -> tuple[str, str, str, str, str, str, str, str, list[str], list[str], list[str]]:
        act = str(p.get("action") or "patch_style")
        rep = str(p.get("reply") or "Підготував зміни стилю.")
        if act in ("create_style", "redesign_style") and isinstance(p.get("full_style"), dict):
            full = p["full_style"]
            c = encode_css_svg_data_uris(str(full.get("css") if full.get("css") is not None else orig_css))
            fh = str(full.get("front_html") if full.get("front_html") is not None else orig_front_html)
            bh = str(full.get("back_html") if full.get("back_html") is not None else orig_back_html)
            q = str(full.get("qfmt") if full.get("qfmt") is not None else orig_qfmt)
            a = str(full.get("afmt") if full.get("afmt") is not None else orig_afmt)
            nm = str(full.get("name") or style_name)
            ext = find_external_urls(c) + find_external_urls(fh) + find_external_urls(bh) + find_external_urls(q) + find_external_urls(a)
            summary = ["Повний редизайн стилю" if act == "redesign_style" else "Створено новий варіант стилю"]
            return act, rep, nm, c, fh, bh, q, a, summary, [], ext

        nc, ca, cm = apply_text_patches(orig_css, p.get("css_patches"))
        nfh, fha, fhm = apply_text_patches(orig_front_html or "{{CONTENT}}", p.get("front_html_patches"))
        nbh, bha, bhm = apply_text_patches(orig_back_html or "{{CONTENT}}", p.get("back_html_patches"))
        if not p.get("front_html_patches") and not orig_front_html:
            nfh = orig_front_html
        if not p.get("back_html_patches") and not orig_back_html:
            nbh = orig_back_html
        nq, qa, qm = apply_text_patches(orig_qfmt, p.get("qfmt_patches"))
        na, aa, am = apply_text_patches(orig_afmt, p.get("afmt_patches"))
        nc = encode_css_svg_data_uris(nc)
        ext = find_external_urls(nc) + find_external_urls(nfh) + find_external_urls(nbh) + find_external_urls(nq) + find_external_urls(na)
        return act, rep, style_name, nc, nfh, nbh, nq, na, (ca + fha + bha + qa + aa), (cm + fhm + bhm + qm + am), ext

    action, reply_text, final_name, new_css, new_front_html, new_back_html, new_qfmt, new_afmt, diff_summary, all_missing, ext_urls = _evaluate(parsed)

    if action == "answer_only":
        return {"reply": reply_text, "style_proposal": None}

    dead_q = _active_dead_question_selectors(action, new_css, parsed.get("css_patches"))

    if all_missing or ext_urls or dead_q:
        retry_reply = await ask_fn(
            prompt_text=_build_style_prompt(
                message,
                working_style,
                retry_missing=all_missing or None,
                retry_external_urls=ext_urls or None,
                retry_dead_question_selectors=dead_q or None,
            ),
            history_list=[],
            file_bytes=None,
            mime_type=None,
            brain_mode="style",
            system_instruction_override=STYLE_SYSTEM_PROMPT,
            user_id=user_id,
        )
        retry_parsed = parse_style_proposal_json(retry_reply)
        if retry_parsed:
            parsed = retry_parsed
            action, reply_text, final_name, new_css, new_front_html, new_back_html, new_qfmt, new_afmt, diff_summary, all_missing, ext_urls = _evaluate(parsed)
            dead_q = _active_dead_question_selectors(action, new_css, parsed.get("css_patches"))

    if ext_urls:
        return {
            "reply": (
                f"Відхилено патч: модель використала заборонений зовнішній URL ({ext_urls[0]}). "
                "Спробуйте попросити вбудовану SVG-ілюстрацію."
            ),
            "style_proposal": None,
        }

    if dead_q:
        return {
            "reply": (
                f"Відхилено патч: селектор `{dead_q[0]}` не спрацює, бо поле «{first_field}» "
                "не має дочірнього `.anki-field-name`. Використовуйте `.anki-question::before` "
                "або елемент у `front_html`."
            ),
            "style_proposal": None,
        }

    if all_missing and not diff_summary:
        return {
            "reply": (
                f"Не вдалося точно застосувати патч (не знайдено фрагмент: "
                f"`{all_missing[0][:80]}`). Спробуйте уточнити запит."
            ),
            "style_proposal": None,
        }

    if action == "patch_style" and not diff_summary:
        return {"reply": reply_text, "style_proposal": None}

    # Генерація фонового зображення через Gemini Image API вимкнена за замовчуванням (ENABLE_AI_IMAGE_GEN=false)
    image_prompt = str(parsed.get("image_prompt") or "").strip()
    if ENABLE_AI_IMAGE_GEN and image_prompt:
        generated_media = await generate_style_background_image(image_prompt)
        if generated_media:
            _fname, media_url = generated_media
            if "{{BG_IMAGE_URL}}" in new_css:
                new_css = new_css.replace("{{BG_IMAGE_URL}}", media_url)
            elif media_url not in new_css:
                new_css = (
                    f"{new_css}\n\n"
                    "body, .card {\n"
                    f"  background-image: linear-gradient(rgba(16, 14, 24, 0.56), rgba(16, 14, 24, 0.72)), url(\"{media_url}\");\n"
                    "  background-size: cover;\n"
                    "  background-position: center;\n"
                    "  background-repeat: no-repeat;\n"
                    "}\n"
                )
            diff_summary.append("Додано фонову ілюстрацію")
        else:
            new_css = re.sub(
                r"""url\(\s*['"]?\{\{BG_IMAGE_URL\}\}['"]?\s*\)\s*,?\s*""",
                "",
                new_css,
            ).replace("{{BG_IMAGE_URL}}", "")
            warning_note = (
                "⚠️ Не вдалося згенерувати фонову ілюстрацію через Image API "
                "(перевірте квоту/ліміти моделі в Моніторі процесів)."
            )
            diff_summary.append(warning_note)
            if warning_note not in reply_text:
                reply_text = f"{reply_text}\n\n{warning_note}"
    elif "{{BG_IMAGE_URL}}" in new_css:
        new_css = re.sub(
            r"""url\(\s*['"]?\{\{BG_IMAGE_URL\}\}['"]?\s*\)\s*,?\s*""",
            "",
            new_css,
        ).replace("{{BG_IMAGE_URL}}", "")

    # Валідуємо оболонки стилю (front_html / back_html) та збереження {{Field}}
    if new_front_html != orig_front_html or new_back_html != orig_back_html or (
        action in ("create_style", "redesign_style") and (new_front_html or new_back_html)
    ):
        ok_shell, shell_err = validate_style_shells(new_front_html, new_back_html, new_css)
        if not ok_shell:
            return {"reply": f"Відхилено патч оболонки: {shell_err}", "style_proposal": None}

    if new_qfmt != orig_qfmt or new_afmt != orig_afmt:
        ok, err_msg = validate_template_placeholders(orig_qfmt, orig_afmt, new_qfmt, new_afmt, fields)
        if not ok:
            return {"reply": f"Відхилено патч шаблону: {err_msg}", "style_proposal": None}

    from services.sanitize import sanitize_card_html, sanitize_style_payload

    new_css, new_front_html, new_back_html = sanitize_style_payload(
        new_css,
        new_front_html,
        new_back_html,
    )
    new_qfmt = sanitize_card_html(new_qfmt)
    new_afmt = sanitize_card_html(new_afmt)

    return {
        "reply": reply_text,
        "style_proposal": {
            "action": action,
            "style_id": style_obj.get("id") or "",
            "style_name": final_name,
            "original_css": orig_css,
            "proposed_css": new_css,
            "original_front_html": orig_front_html,
            "proposed_front_html": new_front_html,
            "original_back_html": orig_back_html,
            "proposed_back_html": new_back_html,
            "original_qfmt": orig_qfmt,
            "proposed_qfmt": new_qfmt,
            "original_afmt": orig_afmt,
            "proposed_afmt": new_afmt,
            "fields": fields,
            "diff_summary": diff_summary,
        },
    }
