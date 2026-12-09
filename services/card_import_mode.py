"""Оркестрація режиму `import` (Перенос карток): 1-в-1 парсинг + легка стилізація або батчевий fallback."""

import asyncio
import json
import os
import re
from collections.abc import Awaitable, Callable
from typing import Any

from services.card_import_parser import parse_structured_cards
from services.chunked_cards import _merge_parsed_cards, get_high_rpd_chain, split_text_into_chunks
from services.css import build_card_templates
from services.json_repair import parse_reply, repair_json

_STYLE_REQUEST_RE = re.compile(
    r"(?:стил[ьію]|дизайн|оформлен|колір|кольор|фон|тема|темн|світл|неон|мінімал|шрифт|css|шаблон|перестиліз)",
    re.IGNORECASE,
)

_IMPORT_STYLE_SYSTEM_PROMPT = """ТИ — дизайнер Anki-карток. Тобі передають ТІЛЬКИ список полів `field_names`, 1–2 приклади карток і побажання користувача.
Твоє єдине завдання — підібрати влучну назву колоди (`deck_name`) та згенерувати гарний, чистий Anki CSS і за потреби HTML-оболонки (`front_html`, `back_html`) зі слотом `{{CONTENT}}`.

ПРАВИЛА:
1. Поверни ТІЛЬКИ валідний JSON без жодного тексту навколо:
{
  "deck_name": "Коротка назва колоди",
  "css": "валідний CSS (.card, .anki-question, .anki-field, .anki-field-name, .anki-field-value, #answer)",
  "front_html": "",
  "back_html": ""
}
2. Якщо використовуєш `front_html` або `back_html`, вони ОБОВ'ЯЗКОВО мають містити `{{CONTENT}}` (або `{{FRONT_SIDE}}` і `{{BACK_CONTENT}}`), щоб туди автоматично підставилися всі поля колоди (включно з опційними `{{#Поле}}...{{/Поле}}`).
3. НЕ повертай масив `cards` — самі картки вже перенесено 1-в-1 на бекенді.
4. Заборонені зовнішні URL (`http://`, `https://`) у CSS чи HTML."""


def _user_wants_style_generation(message: str) -> bool:
    return bool(_STYLE_REQUEST_RE.search(message or ""))


def _derive_deck_name(message: str, filename: str | None) -> str:
    if filename:
        stem = os.path.splitext(os.path.basename(filename))[0].strip()
        if stem:
            return re.sub(r"[_]+", " ", stem)[:80]
    msg = (message or "").strip()
    if msg and len(msg) <= 60 and "\n" not in msg and not _user_wants_style_generation(msg):
        return msg
    return "Імпортована колода"


def _extract_style_json(raw_reply: str) -> dict[str, Any]:
    text = (raw_reply or "").strip()
    if not text:
        return {}
    for candidate in (text, repair_json(text)):
        if not candidate:
            continue
        start = candidate.find("{")
        end = candidate.rfind("}")
        if start != -1 and end > start:
            try:
                obj = json.loads(candidate[start : end + 1])
                if isinstance(obj, dict):
                    return obj
            except Exception:
                continue
    return {}


async def run_import_mode(
    *,
    message: str,
    file_bytes: bytes | None,
    filename: str | None,
    mime_type: str | None,
    style_obj: dict[str, Any] | None,
    style_name: str,
    style_css: str,
    user_id: str | None,
    ask_fn: Callable[..., Awaitable[str]],
    monitor: Any,
    cancel_event: asyncio.Event | None = None,
    user_chain: list[dict[str, Any]] | list[str] | None = None,
) -> dict[str, Any]:
    """Виконує режим `import`: детермінований 1-в-1 парсинг + (опційно) 1 легкий запит стилю або батчевий fallback."""
    source_text = ""
    if file_bytes is not None:
        source_text = file_bytes.decode("utf-8", errors="replace").strip()
    elif (message or "").strip():
        source_text = message.strip()

    if not source_text:
        return {
            "reply": "Надішли файл або встав текст із готовими картками для переносу.",
            "cards": [],
            "model": {"deck_name": "", "field_names": [], "css": "", "templates": []},
        }

    parsed = parse_structured_cards(source_text)

    if parsed.is_confident and parsed.cards:
        field_names = parsed.field_names
        cards = parsed.cards
        chosen_css = (style_obj.get("css") if style_obj else style_css) or ""
        front_html = (style_obj.get("frontHtml") if style_obj else "") or ""
        back_html = (style_obj.get("backHtml") if style_obj else "") or ""
        has_existing_style = bool(chosen_css.strip() or front_html.strip() or back_html.strip())

        deck_name = _derive_deck_name(message, filename)

        # Якщо стиль не обрано або користувач просить згенерувати/змінити дизайн — 1 легкий виклик LLM
        if not has_existing_style or _user_wants_style_generation(message):
            monitor.step_description = f"Перенесено {len(cards)} карток · підбір стилю"
            monitor.log_event(monitor.step_description, level="info")

            sample_cards = cards[:2]
            compact_samples = [
                {k: (v[:160] + "…" if len(v) > 160 else v) for k, v in c.items()}
                for c in sample_cards
            ]
            style_prompt = (
                f"Назва файлу: {filename or 'немає'}\n"
                f"Побажання користувача: {message or 'гарний сучасний читабельний Anki-стиль'}\n"
                f"Поля колоди ({len(field_names)}): {json.dumps(field_names, ensure_ascii=False)}\n"
                f"Приклади карток: {json.dumps(compact_samples, ensure_ascii=False)}\n"
                + (f"Поточний CSS (можна адаптувати): {chosen_css[:3000]}\n" if chosen_css else "")
            )
            raw_style = await ask_fn(
                prompt_text=style_prompt,
                history_list=[],
                file_bytes=None,
                mime_type=None,
                style_name=style_name,
                style_css="",
                user_id=user_id,
                brain_mode="import",
                system_instruction_override=_IMPORT_STYLE_SYSTEM_PROMPT,
                last_cards=None,
                user_chain=user_chain,
            )
            style_data = _extract_style_json(raw_style)
            from services.sanitize import sanitize_style_payload
            from services.style_editor import encode_css_svg_data_uris, validate_style_shells

            if isinstance(style_data.get("deck_name"), str) and style_data["deck_name"].strip():
                deck_name = style_data["deck_name"].strip()
            if isinstance(style_data.get("css"), str) and style_data["css"].strip():
                chosen_css = encode_css_svg_data_uris(style_data["css"].strip())
            if isinstance(style_data.get("front_html"), str) and "{{CONTENT}}" in style_data["front_html"]:
                front_html = style_data["front_html"].strip()
            if isinstance(style_data.get("back_html"), str) and (
                "{{CONTENT}}" in style_data["back_html"]
                or "{{BACK_CONTENT}}" in style_data["back_html"]
            ):
                back_html = style_data["back_html"].strip()

            chosen_css, front_html, back_html = sanitize_style_payload(
                chosen_css,
                front_html,
                back_html,
            )
            ok_shell, _ = validate_style_shells(front_html, back_html, chosen_css)
            if not ok_shell:
                front_html = ""
                back_html = ""
        else:
            monitor.step_description = f"Перенесено {len(cards)} карток 1-в-1 без LLM"
            monitor.log_event(monitor.step_description, level="info")

        templates = build_card_templates(
            field_names,
            front_html=front_html,
            back_html=back_html,
        )
        final_json = {
            "deck_name": deck_name,
            "model": {
                "name": "ImportedAnkiModel",
                "fields": field_names,
                "css": chosen_css,
                "templates": templates,
            },
            "cards": [{"fields": c} for c in cards],
        }
        return {
            "reply": json.dumps(final_json, ensure_ascii=False),
            "cards": cards,
            "model": {
                "deck_name": deck_name,
                "field_names": field_names,
                "css": chosen_css,
                "templates": templates,
            },
        }

    # Суворий батчевий fallback (невеликі батчі по ~10–12 карток / ~12 КБ) для нестандартної розмітки
    batches = split_text_into_chunks(source_text, max_chars=12_000)
    total_batches = max(1, len(batches))
    effective_chain = user_chain if user_chain else get_high_rpd_chain(None)
    collected: list[dict[str, Any]] = []
    seen_keys: set[str] = set()
    meta: dict[str, Any] = {}
    last_raw = ""

    for idx, batch_text in enumerate(batches):
        if (cancel_event and cancel_event.is_set()) or (
            user_id and getattr(monitor, "is_user_cancelled", None) and monitor.is_user_cancelled(user_id)
        ):
            raise asyncio.CancelledError("Перенос скасовано користувачем")

        monitor.step_description = (
            f"Батч-перенос {idx + 1}/{total_batches} · зібрано {len(collected)} карток"
        )
        monitor.log_event(monitor.step_description, level="info")

        batch_prompt = (
            f"{message}\n\n"
            f"[РЕЖИМ ПЕРЕНОСУ 1-В-1 · ЧАСТИНА {idx + 1} З {total_batches}]\n"
            "Перенеси ВСІ картки з цього фрагмента ДОСЛІВНО без скорочень і пропусків. "
            "Поверни ТІЛЬКИ валідний JSON (deck_name, model, cards).\n\n"
            f"{batch_text}"
        )
        reply = await ask_fn(
            prompt_text=batch_prompt,
            history_list=[],
            file_bytes=None,
            mime_type=None,
            style_name=style_name,
            style_css="",
            user_id=user_id,
            brain_mode="import",
            last_cards=None,
            user_chain=effective_chain,
        )
        last_raw = reply
        parsed_batch = parse_reply(reply)
        added, batch_keys = _merge_parsed_cards(parsed_batch, collected, seen_keys, meta)

        finish_getter = getattr(monitor, "get_user_finish_reason", None)
        finish_reason = (
            str(finish_getter(user_id) or "")
            if callable(finish_getter)
            else str(getattr(monitor, "last_finish_reason", "") or "")
        )
        if finish_reason == "MAX_TOKENS" and batch_keys:
            cont_prompt = (
                f"[ПРОДОВЖЕННЯ ПЕРЕНОСУ ЧАСТИНИ {idx + 1} З {total_batches}]\n"
                f"Уже перенесено: {json.dumps(batch_keys[-40:], ensure_ascii=False)}.\n"
                "Перенеси решту карток із цього фрагмента ДОСЛІВНО. Поверни ТІЛЬКИ JSON.\n\n"
                f"{batch_text}"
            )
            cont_reply = await ask_fn(
                prompt_text=cont_prompt,
                history_list=[],
                file_bytes=None,
                mime_type=None,
                style_name=style_name,
                style_css="",
                user_id=user_id,
                brain_mode="import",
                last_cards=None,
                user_chain=effective_chain,
            )
            _merge_parsed_cards(parse_reply(cont_reply), collected, seen_keys, meta)

    if not collected:
        return {
            "reply": last_raw,
            "cards": [],
            "model": {"deck_name": "", "field_names": [], "css": "", "templates": []},
        }

    from services.json_repair import normalize_cards_for_frontend

    model_obj = meta.get("model") or {}
    field_names = model_obj.get("fields") or []
    chosen_css = (style_obj.get("css") if style_obj else style_css) or model_obj.get("css") or ""
    front_html = (style_obj.get("frontHtml") if style_obj else "") or ""
    back_html = (style_obj.get("backHtml") if style_obj else "") or ""
    templates = (
        build_card_templates(field_names, front_html=front_html, back_html=back_html)
        if field_names and (front_html or back_html)
        else (model_obj.get("templates") or [])
    )
    deck_name = meta.get("deck_name") or _derive_deck_name(message, filename)
    final_payload = {
        "deck_name": deck_name,
        "model": {
            "name": model_obj.get("name") or "ImportedAnkiModel",
            "fields": field_names,
            "css": chosen_css,
            "templates": templates,
        },
        "cards": collected,
    }
    return {
        "reply": json.dumps(final_payload, ensure_ascii=False),
        "cards": normalize_cards_for_frontend(final_payload),
        "model": {
            "deck_name": deck_name,
            "field_names": field_names,
            "css": chosen_css,
            "templates": templates,
        },
    }
