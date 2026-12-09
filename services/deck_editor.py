"""Точковий AI-редактор карток колоди по note_id із батчінгом і валідацією полів."""

import asyncio
import json
import re
from collections.abc import Awaitable, Callable
from typing import Any

from services.json_repair import clean_field_value, repair_json

DECK_BATCH_THRESHOLD = 20
DECK_BATCH_SIZE = 15
DECK_DYNAMIC_BATCH_THRESHOLD = 40
DECK_BATCH_MAX_CHARS = 32_000
DECK_BATCH_MAX_NOTES = 60

DECK_SYSTEM_PROMPT = """ТИ — точний редактор існуючої колоди Anki.
Тобі передано список реальних полів колоди (`field_names`) і поточні нотатки (`notes`) із точним `note_id`.

ПРАВИЛА:
1. Повертай ТІЛЬКИ чистий JSON без markdown-обгортки та зайвого тексту.
2. Замість перезапису всієї колоди повертай ТІЛЬКИ точкові операції у масиві `operations`:
   - `{"op": "update", "note_id": "<існуючий note_id>", "fields": { ...повний або змінений словник полів... }}`
   - `{"op": "add", "fields": { ...усі поля з field_names... }}`
   - `{"op": "delete", "note_id": "<існуючий note_id>"}`
3. НЕ вигадуй нові назви полів і НЕ видаляй існуючі поля стилю колоди. Використовуй лише ключі з `field_names`.
4. Для необов'язкових порожніх полів став `""` (ніколи "—", "немає", "N/A").
5. Формули у полях пиши в LaTeX з роздільниками \\\\( ... \\\\) або \\\\[ ... \\\\] (подвійні слеші у JSON!).
6. Якщо жодна нотатка з переданого батча не потребує змін — поверни `"operations": []`.

ФОРМАТ ВІДПОВІДІ (тільки JSON):
{
  "reply": "Короткий опис змін українською",
  "operations": [
    {"op": "update", "note_id": "uuid", "fields": {"Питання": "...", "Відповідь": "..."}}
  ]
}"""


def parse_deck_ops_json(raw_text: str) -> dict[str, Any] | None:
    """Парсить JSON-відповідь з операціями над нотатками колоди."""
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
            if isinstance(parsed, dict) and isinstance(parsed.get("operations"), list):
                return parsed
        except Exception:
            continue
    return None


def validate_deck_operations(
    operations: list[dict[str, Any]],
    deck_fields: list[str],
    existing_notes_by_id: dict[str, dict[str, str]],
) -> tuple[list[dict[str, Any]], list[dict[str, Any]], dict[str, int]]:
    """Валідує операції та доповнює поля за схемою колоди без втрати жодного поля."""
    validated: list[dict[str, Any]] = []
    preview_items: list[dict[str, Any]] = []
    counts = {"updated": 0, "added": 0, "deleted": 0}
    fields_order = [f for f in deck_fields if isinstance(f, str) and f.strip()] or ["Питання", "Відповідь"]

    for raw_op in operations or []:
        if not isinstance(raw_op, dict):
            continue
        op_type = str(raw_op.get("op") or "").strip().lower()
        note_id = str(raw_op.get("note_id") or "").strip()

        if op_type == "delete":
            if not note_id or note_id not in existing_notes_by_id:
                continue
            validated.append({"op": "delete", "note_id": note_id})
            preview_items.append({
                "op": "delete",
                "note_id": note_id,
                "before": dict(existing_notes_by_id[note_id]),
                "after": None,
            })
            counts["deleted"] += 1
            continue

        raw_fields = raw_op.get("fields")
        if not isinstance(raw_fields, dict):
            continue

        if op_type == "update":
            if not note_id or note_id not in existing_notes_by_id:
                continue
            before_vals = existing_notes_by_id[note_id]
            merged_vals: dict[str, str] = {}
            for idx, fname in enumerate(fields_order):
                if fname in raw_fields:
                    merged_vals[fname] = clean_field_value(raw_fields.get(fname, ""), is_first_field=(idx == 0))
                else:
                    merged_vals[fname] = str(before_vals.get(fname, ""))
            if merged_vals == before_vals:
                continue
            validated.append({"op": "update", "note_id": note_id, "fields": merged_vals})
            preview_items.append({
                "op": "update",
                "note_id": note_id,
                "before": dict(before_vals),
                "after": dict(merged_vals),
            })
            counts["updated"] += 1
            continue

        if op_type == "add":
            new_vals = {
                fname: clean_field_value(raw_fields.get(fname, ""), is_first_field=(idx == 0))
                for idx, fname in enumerate(fields_order)
            }
            if not any(new_vals.values()):
                continue
            validated.append({"op": "add", "fields": new_vals})
            preview_items.append({
                "op": "add",
                "note_id": None,
                "before": None,
                "after": dict(new_vals),
            })
            counts["added"] += 1

    return validated, preview_items, counts


def _split_deck_batches(notes: list[dict[str, Any]]) -> list[list[dict[str, Any]]]:
    """Розбиває нотатки на батчі: по 15 до 40 карток, і динамічно за обсягом символів для великих колод."""
    if len(notes) <= DECK_BATCH_THRESHOLD:
        return [notes]
    if len(notes) <= DECK_DYNAMIC_BATCH_THRESHOLD:
        return [notes[i : i + DECK_BATCH_SIZE] for i in range(0, len(notes), DECK_BATCH_SIZE)]

    batches: list[list[dict[str, Any]]] = []
    cur: list[dict[str, Any]] = []
    cur_chars = 0
    for note in notes:
        note_chars = sum(len(str(v or "")) for v in (note.get("values") or {}).values()) + 64
        if cur and (len(cur) >= DECK_BATCH_MAX_NOTES or cur_chars + note_chars > DECK_BATCH_MAX_CHARS):
            batches.append(cur)
            cur = []
            cur_chars = 0
        cur.append(note)
        cur_chars += note_chars
    if cur:
        batches.append(cur)
    return batches


def _build_deck_batch_prompt(
    message: str,
    deck_title: str,
    field_names: list[str],
    batch_notes: list[dict[str, Any]],
    batch_index: int,
    total_batches: int,
) -> tuple[str, dict[str, str]]:
    index_to_uuid: dict[str, str] = {}
    notes_payload: list[dict[str, Any]] = []
    for idx, n in enumerate(batch_notes, start=1):
        short_id = str(idx)
        real_id = str(n.get("id") or "")
        if real_id:
            index_to_uuid[short_id] = real_id
        notes_payload.append({"note_id": short_id, "fields": n.get("values") or {}})

    prompt = (
        f"Колода: «{deck_title}»\n"
        f"Поля колоди (обов'язкові ключі): {json.dumps(field_names, ensure_ascii=False)}\n"
        f"Батч {batch_index + 1} з {total_batches} (нотаток у батчі: {len(notes_payload)})\n"
        f"Запит користувача: {message}\n"
        + ("Якщо користувач просить додати нові картки, додай їх ТІЛЬКИ в батчі 1.\n" if batch_index > 0 else "")
        + f"<<<NOTES>>>\n{json.dumps(notes_payload, ensure_ascii=False)}\n<<<END_NOTES>>>"
    )
    return prompt, index_to_uuid


async def run_deck_brain(
    message: str,
    deck_obj: dict[str, Any],
    ask_fn: Callable[..., Awaitable[str]],
    monitor: Any = None,
    user_id: str | None = None,
) -> dict[str, Any]:
    """Виконує режим редагування колоди з батчінгом (по 15 нотаток при >20 картках)."""
    deck_id = str(deck_obj.get("id") or "")
    deck_title = str(deck_obj.get("title") or "Колода")
    field_names = list(deck_obj.get("fieldNames") or ["Питання", "Відповідь"])
    notes = list(deck_obj.get("cards") or [])
    existing_by_id: dict[str, dict[str, str]] = {
        str(n.get("id")): {
            fname: str((n.get("values") or {}).get(fname, ""))
            for fname in field_names
        }
        for n in notes
        if n.get("id")
    }

    batches = _split_deck_batches(notes)

    raw_operations: list[dict[str, Any]] = []
    replies: list[str] = []
    total_notes = len(notes)
    processed_notes = 0

    for idx, batch in enumerate(batches):
        if (
            user_id
            and monitor is not None
            and getattr(monitor, "is_user_cancelled", None)
            and monitor.is_user_cancelled(user_id)
        ):
            raise asyncio.CancelledError("Редагування колоди скасовано користувачем")

        if monitor is not None and len(batches) > 1:
            monitor.step_description = f"Оброблено {processed_notes} / {total_notes} карток"
            monitor.log_event(
                f"Колода «{deck_title}»: батч {idx + 1}/{len(batches)} ({processed_notes}/{total_notes})",
                level="info",
                user_id=user_id,
            )

        prompt_text, index_to_uuid = _build_deck_batch_prompt(
            message=message,
            deck_title=deck_title,
            field_names=field_names,
            batch_notes=batch,
            batch_index=idx,
            total_batches=len(batches),
        )
        raw_reply = await ask_fn(
            prompt_text=prompt_text,
            history_list=[],
            file_bytes=None,
            mime_type=None,
            brain_mode="deck",
            system_instruction_override=DECK_SYSTEM_PROMPT,
            user_id=user_id,
        )
        parsed = parse_deck_ops_json(raw_reply)
        if parsed:
            if parsed.get("reply"):
                replies.append(str(parsed["reply"]))
            for op in parsed.get("operations") or []:
                if idx > 0 and isinstance(op, dict) and str(op.get("op") or "").lower() == "add":
                    continue
                if isinstance(op, dict):
                    raw_nid = str(op.get("note_id") or "").strip()
                    if raw_nid in index_to_uuid:
                        op = {**op, "note_id": index_to_uuid[raw_nid]}
                raw_operations.append(op)
        elif len(batches) == 1:
            return {"reply": raw_reply, "deck_proposal": None}

        processed_notes += len(batch)
        if monitor is not None and len(batches) > 1:
            monitor.step_description = f"Оброблено {processed_notes} / {total_notes} карток"

    validated_ops, preview_items, counts = validate_deck_operations(
        raw_operations,
        field_names,
        existing_by_id,
    )

    summary_reply = replies[0] if replies else "Підготував зміни для колоди."
    if not validated_ops:
        return {"reply": summary_reply, "deck_proposal": None}

    return {
        "reply": summary_reply,
        "deck_proposal": {
            "deck_id": deck_id,
            "deck_title": deck_title,
            "field_names": field_names,
            "operations": validated_ops,
            "preview_items": preview_items,
            "updated": counts["updated"],
            "added": counts["added"],
            "deleted": counts["deleted"],
        },
    }
