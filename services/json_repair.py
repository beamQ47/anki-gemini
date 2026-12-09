"""Виправлення поширених помилок JSON від LLM."""

import json
import re
from typing import Any

EMPTY_FIELD_PLACEHOLDERS = {
    "—", "–", "-", "―", "‒",
    "немає", "нема", "відсутнє", "відсутня", "відсутній",
    "н/д", "n/d", "n/a",
    "не застосовується", "немає даних", "без позначення",
    ".", "…", "...",
}

_CASE_SENSITIVE_PLACEHOLDERS = {"none", "null", "NONE", "NULL"}

_LATEX_COMMANDS_NRTBF = frozenset({
    # n
    "nabla", "natural", "ne", "nearrow", "neg", "neq", "newline", "nexists",
    "ni", "nless", "ngtr", "nleq", "ngeq", "nmid", "norm", "not", "notin",
    "nparallel", "nsim", "nsubseteq", "nsupseteq", "nu", "nwarrow",
    # r
    "rangle", "rceil", "rfloor", "rho", "right", "Rightarrow", "rightarrow",
    "rightleftharpoons", "rightsquigarrow", "rm", "mathrm", "mathbf", "mathbb",
    "mathcal", "mathfrak", "mathsf", "mathtt",
    # t
    "tan", "tanh", "tau", "text", "textbf", "textit", "textrm", "textsf",
    "texttt", "tfrac", "therefore", "Theta", "theta", "thickapprox", "tilde",
    "times", "to", "top", "triangle", "triangledown", "triangleleft",
    "triangleright", "triangleq", "twoheadrightarrow",
    # b
    "bar", "because", "begin", "beta", "beth", "bf", "bigcap", "bigcirc",
    "bigcup", "bigodot", "bigoplus", "bigotimes", "bigsqcup", "biguplus",
    "bigvee", "bigwedge", "Big", "big", "Bigg", "bigg", "binom", "bmod",
    "bot", "bowtie", "boxdot", "boxed", "boxminus", "boxplus", "boxtimes",
    "bullet",
    # f
    "flat", "forall", "frac", "frown",
})


JsonDict = dict[str, Any]
JsonList = list[Any]


def is_field_placeholder(value: Any) -> bool:
    """Визначає, чи є значення поля філером/заглушкою."""
    if value is None:
        return True
    raw = str(value)
    raw = re.sub(r"<[^>]+>", "", raw)
    raw = raw.replace("&nbsp;", " ")
    raw = re.sub(r"[\s\u200b-\u200d\ufeff\u00a0]+", " ", raw).strip()
    if not raw:
        return True
    if raw in _CASE_SENSITIVE_PLACEHOLDERS:
        return True
    return raw in EMPTY_FIELD_PLACEHOLDERS or raw.lower() in EMPTY_FIELD_PLACEHOLDERS


def clean_field_value(raw: Any, is_first_field: bool = False) -> str:
    """Очищає значення поля від заглушок Gemini."""
    if raw is None:
        return ""
    text = str(raw).strip()
    text = re.sub(r"^[\s\u200b-\u200d\ufeff\u00a0]+|[\s\u200b-\u200d\ufeff\u00a0]+$", "", text)
    if not is_first_field and is_field_placeholder(text):
        return ""
    return text


def repair_json(text: str) -> str:
    """Виправляє поширені помилки JSON від LLM:
    1. Неекрановані бекслеші LaTeX (наприклад \\vec, \\alpha, \\frac, \\cdot тощо).
    2. Сирі переноси рядків всередині рядкових значень "".
    3. Висячі коми перед } та ].
    4. Незакриті дужки або лапки, якщо генерація обірвалася.
    """
    if not text:
        return ""

    cleaned = re.sub(r'```(?:json)?', '', text)
    cleaned = re.sub(r'```', '', cleaned).strip()

    start = cleaned.find("{")
    end = cleaned.rfind("}")
    if start == -1:
        return ""
    if end == -1 or end < start:
        raw = cleaned[start:]
    else:
        raw = cleaned[start : end + 1]

    out = []
    in_string = False
    i = 0
    n = len(raw)

    while i < n:
        ch = raw[i]

        if not in_string:
            if ch == '"':
                in_string = True
                out.append(ch)
            else:
                out.append(ch)
            i += 1
            continue

        # Усередині рядка ""
        if ch == '\\':
            if i + 1 < n:
                next_ch = raw[i + 1]
                # Перевірка на валідний \\uXXXX
                if next_ch == 'u' and i + 5 < n and all(c in '0123456789abcdefABCDEF' for c in raw[i+2:i+6]):
                    out.append(ch)
                    out.append(next_ch)
                    i += 2
                    continue
                # Якщо це \\" або \\\\ або \\/
                if next_ch in {'"', '\\', '/'}:
                    out.append(ch)
                    out.append(next_ch)
                    i += 2
                    continue
                # Якщо це \n, \r, \t, \b, \f:
                if next_ch in {'n', 'r', 't', 'b', 'f'}:
                    j = i + 1
                    while j < n and raw[j].isalpha():
                        j += 1
                    word = raw[i + 1 : j]
                    # Якщо повний токен є відомою LaTeX-командою (напр. \frac, \text, \beta, \nabla, \rho) — екрануємо слеш
                    if word in _LATEX_COMMANDS_NRTBF:
                        out.append('\\\\')
                        out.append(next_ch)
                        i += 2
                        continue
                    else:
                        out.append(ch)
                        out.append(next_ch)
                        i += 2
                        continue
                # Будь-який інший бекслеш (наприклад \\vec, \\alpha, \\{, \\ ) — екрануємо для JSON
                out.append('\\\\')
                out.append(next_ch)
                i += 2
                continue
            else:
                out.append('\\\\')
                i += 1
                continue
        elif ch == '"':
            in_string = False
            out.append(ch)
            i += 1
            continue
        elif ch == '\n':
            out.append('\\n')
            i += 1
            continue
        elif ch == '\r':
            i += 1
            continue
        elif ch == '\t':
            out.append('\\t')
            i += 1
            continue
        else:
            out.append(ch)
            i += 1
            continue

    if in_string:
        out.append('"')

    repaired = "".join(out)
    repaired = re.sub(r',\s*([}\]])', r'\1', repaired)

    # Якщо рядок обірвався — балансуємо дужки
    bracket_stack = []
    in_s = False
    esc = False
    for c in repaired:
        if in_s:
            if esc:
                esc = False
            elif c == '\\':
                esc = True
            elif c == '"':
                in_s = False
        else:
            if c == '"':
                in_s = True
            elif c in '{[':
                bracket_stack.append('}' if c == '{' else ']')
            elif c in '}]':
                if bracket_stack and bracket_stack[-1] == c:
                    bracket_stack.pop()

    if in_s:
        repaired += '"'
    while bracket_stack:
        repaired += bracket_stack.pop()

    return repaired


def extract_cards_regex(text: str) -> JsonDict | None:
    """Запасний парсер: витягує картки регулярними виразами, якщо JSON геть пошкоджений."""
    deck_match = re.search(r'"deck_name"\s*:\s*"([^"\\]*(?:\\.[^"\\]*)*)"', text)
    deck_name = deck_match.group(1) if deck_match else "Згенерована колода"

    card_blocks = re.findall(r'"fields"\s*:\s*\{([^{}]+)\}', text)
    if not card_blocks:
        card_blocks = re.findall(r'\{([^{}]+)\}', text)

    cards: JsonList = []
    field_order: list[str] = []
    seen_fields: set[str] = set()

    for block in card_blocks:
        pairs = re.findall(r'"([^"\\]*(?:\\.[^"\\]*)*)"\s*:\s*"([^"\\]*(?:\\.[^"\\]*)*)"', block)
        if not pairs:
            continue
        card_fields: JsonDict = {}
        for k, v in pairs:
            k_clean = k.encode('utf-8').decode('unicode_escape', errors='ignore') if '\\u' in k else k
            v_clean = v.replace('\\n', '\n').replace('\\t', '\t').replace('\\"', '"').replace('\\\\', '\\')
            card_fields[k_clean] = v_clean
            if k_clean not in seen_fields and k_clean not in {"id", "guid", "position", "createdAt"}:
                seen_fields.add(k_clean)
                field_order.append(k_clean)
        if card_fields:
            cards.append({"fields": card_fields})

    if not cards:
        return None

    return {
        "deck_name": deck_name,
        "model": {"name": "GeneratedModel", "fields": field_order, "css": "", "templates": []},
        "cards": cards
    }


def parse_reply(text: str) -> JsonDict | None:
    if not text:
        return None

    # Спроба 1: чистий валідний JSON
    start = text.find("{")
    end = text.rfind("}")
    if start != -1 and end != -1 and end > start:
        clean_reply = text[start : end + 1]
        try:
            parsed: JsonDict = json.loads(clean_reply)
            if "cards" in parsed or "deck_name" in parsed:
                return parsed
        except json.JSONDecodeError:
            pass

    # Спроба 2: після автоматичного відновлення невалідного JSON
    try:
        repaired = repair_json(text)
        if repaired:
            parsed = json.loads(repaired)
            if "cards" in parsed or "deck_name" in parsed:
                return parsed
    except Exception:
        pass

    # Спроба 3: регулярний витяг сутностей карток
    try:
        fallback = extract_cards_regex(text)
        if fallback and fallback.get("cards"):
            return fallback
    except Exception:
        pass

    return None


def normalize_cards_for_frontend(cards_data: JsonDict) -> list[JsonDict]:
    """Перетворює структуру Gemini на плоску: {ім'я поля: значення}."""
    if not cards_data or "cards" not in cards_data:
        return []

    from anki_ids import sanitize_field_names

    field_names = sanitize_field_names(
        (cards_data.get("model") or {}).get("fields") or []
    )
    structural = {"fields", "values", "id", "guid", "position", "createdAt"}

    result: list[JsonDict] = []
    for card in cards_data.get("cards") or []:
        if not isinstance(card, dict):
            continue

        nested = card.get("fields")
        source = nested if isinstance(nested, dict) else {
            key: value for key, value in card.items() if key not in structural
        }

        names = field_names or sanitize_field_names(list(source.keys()))

        values = {
            name: clean_field_value(source.get(name, ""), is_first_field=(idx == 0))
            for idx, name in enumerate(names)
        }
        if any(values.values()):
            result.append(values)

    return result
