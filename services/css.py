"""CSS обробка: нормалізація, зливання, шаблони карток."""

import html
import re

# Структурні стилі для розділення полей.
FIELD_STYLES_CSS = """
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
/* Формули малює MathJax */
mjx-container {
  max-width: 100%;
  overflow-x: auto;
}
"""

BASE_CARD_CSS = """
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
"""

DEFAULT_UNSTYLED_QA_CSS = """
#qa {
  max-width: 40em;
  margin: 0 auto;
}
"""

CARD_LAYOUT_GUARD_CSS = """
body.card {
  margin-left: auto;
  margin-right: auto;
}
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
}
"""

TemplateDict = dict[str, str]


def extract_imports(css: str) -> tuple[list[str], str]:
    """Витягує безпечні @import правила, які в CSS обов'язково мають бути на початку."""
    from services.sanitize import is_allowed_css_import

    imports: list[str] = []
    rest_lines: list[str] = []
    for line in (css or "").splitlines():
        trimmed = line.strip()
        if trimmed.startswith("@import ") and (trimmed.endswith(";") or ";" in trimmed):
            if is_allowed_css_import(trimmed):
                imports.append(trimmed)
        else:
            rest_lines.append(line)
    return imports, "\n".join(rest_lines)


_CARD_SELECTOR_RE = re.compile(r"(?<![.\w#-])card\b")
_QUESTION_SELECTOR_RE = re.compile(r"(?<![.\w#-])question\b")
_NESTED_AT_RULE_RE = re.compile(r"^@(?:media|supports|container|layer|document|scope|keyframes|-webkit-keyframes)\b", re.IGNORECASE)


def _normalize_selector_chunks(chunks: list[tuple[str, bool]]) -> str:
    parts: list[str] = []
    acc: list[str] = []

    def _flush_acc() -> None:
        if acc:
            text = "".join(acc)
            text = _CARD_SELECTOR_RE.sub(".card", text)
            text = _QUESTION_SELECTOR_RE.sub(".anki-question", text)
            parts.append(text)
            acc.clear()

    for text, can_normalize in chunks:
        if can_normalize:
            acc.append(text)
        else:
            _flush_acc()
            parts.append(text)
    _flush_acc()
    return "".join(parts)


def normalize_card_css(css: str) -> str:
    """Нормалізує селектори CSS від моделей та користувачів:
    1. card { ... } -> .card { ... }
    2. question { ... } -> .anki-question { ... }
    Замінює лише у позиції селектора (поза деклараціями { ... }, рядками та коментарями).
    """
    if not css:
        return ""

    out: list[str] = []
    buf: list[tuple[str, bool]] = []
    block_stack: list[str] = []  # "at" (nested rules) or "decl" (property declarations)
    i = 0
    n = len(css)

    def _flush_verbatim() -> None:
        if buf:
            out.extend(seg for seg, _ in buf)
            buf.clear()

    def _in_decl_block() -> bool:
        return bool(block_stack and block_stack[-1] == "decl")

    while i < n:
        ch = css[i]

        # Коментар /* ... */
        if ch == "/" and i + 1 < n and css[i + 1] == "*":
            end = css.find("*/", i + 2)
            seg = css[i:] if end == -1 else css[i : end + 2]
            buf.append((seg, False))
            i = n if end == -1 else end + 2
            continue

        # Рядок "..." або '...'
        if ch in ('"', "'"):
            quote = ch
            j = i + 1
            while j < n:
                if css[j] == "\\" and j + 1 < n:
                    j += 2
                    continue
                if css[j] == quote:
                    j += 1
                    break
                j += 1
            buf.append((css[i:j], False))
            i = j
            continue

        # url(...)
        if css[i : i + 4].lower() == "url(" and (i == 0 or not (css[i - 1].isalnum() or css[i - 1] in "_-")):
            j = i + 4
            depth = 1
            while j < n and depth > 0:
                if css[j] in ('"', "'"):
                    q = css[j]
                    j += 1
                    while j < n:
                        if css[j] == "\\" and j + 1 < n:
                            j += 2
                            continue
                        if css[j] == q:
                            j += 1
                            break
                        j += 1
                    continue
                if css[j] == "(":
                    depth += 1
                elif css[j] == ")":
                    depth -= 1
                j += 1
            buf.append((css[i:j], False))
            i = j
            continue

        if ch == "{":
            raw_header = "".join(seg for seg, _ in buf)
            stripped_header = raw_header.lstrip()
            if _in_decl_block():
                _flush_verbatim()
                block_stack.append("decl")
            elif stripped_header.startswith("@") and _NESTED_AT_RULE_RE.match(stripped_header):
                _flush_verbatim()
                block_stack.append("at")
            elif stripped_header.startswith("@"):
                _flush_verbatim()
                block_stack.append("decl")
            else:
                out.append(_normalize_selector_chunks(buf))
                buf.clear()
                block_stack.append("decl")
            out.append("{")
            i += 1
            continue

        if ch == "}":
            _flush_verbatim()
            if block_stack:
                block_stack.pop()
            out.append("}")
            i += 1
            continue

        if ch == ";" and not _in_decl_block():
            _flush_verbatim()
            out.append(";")
            i += 1
            continue

        buf.append((ch, True))
        i += 1

    _flush_verbatim()
    return "".join(out)


def merge_css(user_css: str) -> str:
    """Об'єднує CSS: @import на початку, базові дефолти, стиль користувача та layout-гард центрування."""
    imports, cleaned_user_css = extract_imports(normalize_card_css(user_css))
    parts: list[str] = []
    if imports:
        parts.append("\n".join(imports))
    parts.append(BASE_CARD_CSS.strip())
    parts.append(FIELD_STYLES_CSS.strip())
    if cleaned_user_css.strip():
        parts.append(cleaned_user_css.strip())
        parts.append(CARD_LAYOUT_GUARD_CSS.strip())
    else:
        parts.append(CARD_LAYOUT_GUARD_CSS.strip())
        parts.append(DEFAULT_UNSTYLED_QA_CSS.strip())
    return "\n\n".join(part for part in parts if part)


def _field_attributes(name: str) -> str:
    """Гачок, за яким CSS дістається до конкретного поля."""
    return f' data-field="{html.escape(name, quote=True)}"'


def _wrap_shell(shell: str, content: str) -> str:
    """Підставляє згенерований HTML полів у слот {{CONTENT}} оболонки стилю."""
    s = (shell or "").strip()
    if s and "{{CONTENT}}" in s:
        return s.replace("{{CONTENT}}", content)
    return content


def build_card_templates(
    field_names: list[str],
    front_html: str = "",
    back_html: str = "",
) -> list[TemplateDict]:
    """Єдиний шаблон із підписаними полями та опційною HTML-оболонкою стилю."""
    safe_fields = [str(f) for f in (field_names or []) if str(f).strip()]
    if not safe_fields:
        safe_fields = ["Питання", "Відповідь"]
    head, tail = safe_fields[0], safe_fields[1:]

    inner_front = (
        f'<div class="anki-question anki-field-1"{_field_attributes(head)}>'
        f'{{{{{head}}}}}</div>'
    )

    back_blocks: list[str] = []
    for offset, name in enumerate(tail, start=2):
        back_blocks.append(
            f"{{{{#{name}}}}}"
            f'<div class="anki-field anki-field-{offset}"{_field_attributes(name)}>'
            f'<div class="anki-field-name label">{html.escape(name)}</div>'
            f'<div class="anki-field-value content">{{{{{name}}}}}</div>'
            "</div>"
            f"{{{{/{name}}}}}"
        )
    inner_back = "".join(back_blocks)

    qfmt = _wrap_shell(front_html, inner_front)

    effective_back = (back_html or "").strip()
    if not effective_back and front_html and "{{CONTENT}}" in front_html:
        effective_back = front_html.strip()

    if effective_back and ("{{FRONT_SIDE}}" in effective_back or "{{BACK_CONTENT}}" in effective_back):
        afmt = (
            effective_back
            .replace("{{FRONT_SIDE}}", inner_front)
            .replace("{{BACK_CONTENT}}", inner_back)
        )
    elif effective_back and "{{CONTENT}}" in effective_back:
        combined = f'{inner_front}<hr id="answer">{inner_back}' if tail else inner_front
        afmt = effective_back.replace("{{CONTENT}}", combined)
    else:
        afmt = f'{{{{FrontSide}}}}<hr id="answer">{inner_back}' if tail else f"{{{{{head}}}}}"

    return [{
        "name": "Картка 1",
        "qfmt": qfmt,
        "afmt": afmt,
    }]
