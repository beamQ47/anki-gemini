"""Детермінований парсер готових структурованих карток для режиму `import`."""

import re
from dataclasses import dataclass
from typing import Any

from anki_ids import sanitize_field_names
from services.json_repair import clean_field_value

_CARD_HEADER_LINE_RE = re.compile(
    r"^\s*(?:КАРТКА|CARD)\s*(?:№|#)?\s*\d+\b.*$",
    re.IGNORECASE,
)
_CARD_HEADER_SPLIT_RE = re.compile(
    r"(?m)(?=^\s*(?:КАРТКА|CARD)\s*(?:№|#)\s*\d+\b)",
    re.IGNORECASE,
)
_SEPARATOR_LINE_RE = re.compile(r"(?m)^\s*---+\s*$")
_FIELD_LINE_RE = re.compile(
    r"^([A-Za-zА-Яа-яІіЇїЄєҐґ0-9][A-Za-zА-Яа-яІіЇїЄєҐґ0-9 _\-/()]{0,48}):(?:\s+(.*)|\s*)$"
)
_URL_PREFIX_RE = re.compile(r"^(?:https?|ftp|mailto)$", re.IGNORECASE)


@dataclass
class ParsedImportResult:
    """Результат детермінованого парсингу готових карток."""

    cards: list[dict[str, str]]
    field_names: list[str]
    is_confident: bool
    detected_format: str
    raw_blocks_count: int


def _split_raw_card_blocks(text: str) -> tuple[list[str], str]:
    """Розбиває вхідний текст на сирі блоки карток без втрати даних."""
    cleaned = (text or "").replace("\r\n", "\n").replace("\r", "\n").strip()
    if not cleaned:
        return [], "empty"

    # 1. Пріоритет: явні заголовки `КАРТКА №...` / `CARD #...`
    header_parts = [p.strip() for p in _CARD_HEADER_SPLIT_RE.split(cleaned) if p.strip()]
    if len(header_parts) >= 2:
        blocks: list[str] = []
        for part in header_parts:
            # Прибираємо хвостові `---`, якщо вони були між картками
            part_clean = re.sub(r"(?:\n\s*---+\s*)+$", "", part).strip()
            part_clean = re.sub(r"^(?:\s*---+\s*\n)+", "", part_clean).strip()
            if part_clean:
                blocks.append(part_clean)
        return blocks, "card_header"

    # 2. Розділювач `---`
    sep_parts = [p.strip() for p in _SEPARATOR_LINE_RE.split(cleaned) if p.strip()]
    if len(sep_parts) >= 2:
        return sep_parts, "separator"

    # 3. Один блок або суцільний текст (може містити одну картку з `КАРТКА №1` чи Key: Value)
    return [cleaned], "single"


def _parse_block_fields(block: str) -> list[tuple[str, str]]:
    """Витягує список `(field_name, raw_value)` із одного блоку картки 1-в-1."""
    lines = block.split("\n")
    entries: list[tuple[str, str]] = []
    current_key: str | None = None
    current_lines: list[str] = []

    def _flush() -> None:
        nonlocal current_key, current_lines
        if current_key is None:
            return
        # Прибираємо лише порожні рядки на самому початку/кінці багаторядкового поля
        while current_lines and not current_lines[0].strip():
            current_lines.pop(0)
        while current_lines and not current_lines[-1].strip():
            current_lines.pop()
        entries.append((current_key, "\n".join(current_lines)))
        current_key = None
        current_lines = []

    for idx, line in enumerate(lines):
        if idx == 0 and _CARD_HEADER_LINE_RE.match(line):
            continue
        if _SEPARATOR_LINE_RE.match(line):
            continue

        m = _FIELD_LINE_RE.match(line)
        if m:
            candidate_key = m.group(1).strip()
            if not _URL_PREFIX_RE.match(candidate_key):
                _flush()
                current_key = candidate_key
                first_val = m.group(2) if m.group(2) is not None else ""
                current_lines = [first_val] if first_val else []
                continue

        if current_key is not None:
            current_lines.append(line)

    _flush()
    return entries


def merge_field_names_preserving_order(per_card_keys: list[list[str]]) -> list[str]:
    """Об'єднує назви полів із усіх карток, зберігаючи природний відносний порядок.

    Якщо у картки 1 є [A, B, D], а у картки 2 з'являється опційне поле C перед D,
    воно вставляється безпосередньо перед D (`[A, B, C, D]`), а не в кінець.
    """
    merged: list[str] = []
    seen: set[str] = set()

    for keys in per_card_keys:
        for idx, key in enumerate(keys):
            if key in seen:
                continue

            insert_pos: int | None = None
            # Шукаємо найближчий наступний ключ, який уже є в merged
            for next_key in keys[idx + 1 :]:
                if next_key in seen:
                    insert_pos = merged.index(next_key)
                    break

            # Якщо наступного немає — ставимо одразу після найближчого попереднього
            if insert_pos is None:
                for prev_key in reversed(keys[:idx]):
                    if prev_key in seen:
                        insert_pos = merged.index(prev_key) + 1
                        break

            if insert_pos is None:
                merged.append(key)
            else:
                merged.insert(insert_pos, key)
            seen.add(key)

    return merged


def parse_structured_cards(text: str) -> ParsedImportResult:
    """Детерміновано парсить структурований текст із готовими картками.

    Зберігає 100% тексту полів, переноси рядків, символи `<`, `>`, бектіки тощо.
    """
    blocks, fmt = _split_raw_card_blocks(text)
    if not blocks:
        return ParsedImportResult(
            cards=[],
            field_names=[],
            is_confident=False,
            detected_format=fmt,
            raw_blocks_count=0,
        )

    parsed_entries_per_card: list[list[tuple[str, str]]] = []
    per_card_sanitized_keys: list[list[str]] = []

    for block in blocks:
        raw_entries = _parse_block_fields(block)
        if len(raw_entries) < 2:
            continue

        sanitized_pairs: list[tuple[str, str]] = []
        keys_for_card: list[str] = []
        for raw_key, raw_val in raw_entries:
            clean_names = sanitize_field_names([raw_key])
            if not clean_names:
                continue
            fname = clean_names[0]
            if fname in keys_for_card:
                # Якщо раптом дублікат ключа в межах однієї картки — доклеюємо з переносом
                prev_idx = keys_for_card.index(fname)
                prev_k, prev_v = sanitized_pairs[prev_idx]
                combined_v = f"{prev_v}\n{raw_val}".strip() if prev_v else raw_val
                sanitized_pairs[prev_idx] = (prev_k, combined_v)
                continue
            keys_for_card.append(fname)
            sanitized_pairs.append((fname, raw_val))

        if len(sanitized_pairs) >= 2:
            parsed_entries_per_card.append(sanitized_pairs)
            per_card_sanitized_keys.append(keys_for_card)

    if not parsed_entries_per_card:
        return ParsedImportResult(
            cards=[],
            field_names=[],
            is_confident=False,
            detected_format=fmt,
            raw_blocks_count=len(blocks),
        )

    field_names = merge_field_names_preserving_order(per_card_sanitized_keys)
    cards: list[dict[str, str]] = []
    for pairs in parsed_entries_per_card:
        raw_map = dict(pairs)
        normalized = {
            fname: clean_field_value(raw_map.get(fname, ""), is_first_field=(idx == 0))
            for idx, fname in enumerate(field_names)
        }
        if any(normalized.values()):
            cards.append(normalized)

    # Впевненість: парсер впевнений, якщо розпарсено >= 2 картки і покрито більшість блоків
    # (або 1 валідна структурована картка з >= 2 полями при fmt == "single" з заголовком КАРТКА №)
    is_confident = (
        len(cards) >= 2 and len(cards) >= max(1, int(len(blocks) * 0.7))
    ) or (
        len(cards) == 1 and fmt == "single" and bool(_CARD_HEADER_LINE_RE.match(blocks[0].splitlines()[0]))
    )

    return ParsedImportResult(
        cards=cards,
        field_names=field_names,
        is_confident=is_confident,
        detected_format=fmt,
        raw_blocks_count=len(blocks),
    )


def detect_ready_cards_hint(text: str) -> dict[str, Any]:
    """Швидка евристика для UI/API: чи схожий текст на готові структуровані картки."""
    res = parse_structured_cards(text)
    return {
        "looks_like_cards": res.is_confident and len(res.cards) >= 3,
        "detected_cards": len(res.cards),
        "field_names": res.field_names,
    }
