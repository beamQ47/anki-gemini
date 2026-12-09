"""Автоматичне розбиття великих текстів на чанки та догін карток при обрізанні (MAX_TOKENS)."""

import asyncio
import json
import re
from collections.abc import Awaitable, Callable
from typing import Any

from services.gemini import get_model_chain_for_mode, is_gemma_model
from services.json_repair import parse_reply

LARGE_TEXT_THRESHOLD_BYTES = 30 * 1024
DEFAULT_CHUNK_MAX_CHARS = 90_000
LARGE_CARD_REQUEST_THRESHOLD = 45
MAX_CONTINUATION_PASSES = 5

_COUNT_PATTERNS = (
    re.compile(r"\b(\d{2,4})\s*(?:карт(?:ок|ки|очок|ку)?|cards?|термін(?:ів|и)?|питань|шт\.?)\b", re.IGNORECASE),
    re.compile(r"\b(?:зроби|створи|згенеруй|дай|потрібно|треба)\s+(\d{2,4})\b", re.IGNORECASE),
)

_TEXT_MIME_TYPES = frozenset({"text/plain", "text/markdown", "text/csv"})


def extract_requested_card_count(message: str) -> int | None:
    """Витягує явно замовлену кількість карток із запиту користувача."""
    text = (message or "").strip()
    if not text:
        return None
    for pat in _COUNT_PATTERNS:
        m = pat.search(text)
        if m:
            val = int(m.group(1))
            if 1 <= val <= 2000:
                return val
    return None


def is_large_text_file(file_bytes: bytes | None, mime_type: str | None) -> bool:
    """Повертає True для великих текстових файлів (> 30 КБ), які варто різати на чанки."""
    if not file_bytes or len(file_bytes) <= LARGE_TEXT_THRESHOLD_BYTES:
        return False
    return (mime_type or "").split(";")[0].strip().lower() in _TEXT_MIME_TYPES


_CARD_HEADER_SPLIT_RE = re.compile(
    r"(?m)(?=^(?:КАРТКА|CARD)\s*(?:№|#)\s*\d+\b)"
)
_CARD_SEPARATOR_SPLIT_RE = re.compile(r"(?m)^\s*---+\s*$")


def _split_into_card_blocks(text: str) -> list[str] | None:
    """Розбиває текст по межах карток (`КАРТКА №...` або `---`), якщо таких блоків >= 2."""
    header_parts = [p.strip() for p in _CARD_HEADER_SPLIT_RE.split(text) if p.strip()]
    if len(header_parts) >= 2:
        return header_parts

    sep_parts = [p.strip() for p in _CARD_SEPARATOR_SPLIT_RE.split(text) if p.strip()]
    if len(sep_parts) >= 2:
        return sep_parts

    return None


def split_text_into_chunks(text: str, max_chars: int = DEFAULT_CHUNK_MAX_CHARS) -> list[str]:
    """Розбиває великий текст на чанки по межах карток/абзаців/рядків без розриву слів чи записів."""
    cleaned = (text or "").strip()
    if not cleaned:
        return []
    if len(cleaned) <= max_chars:
        return [cleaned]

    def _split_oversized_block(block: str) -> list[str]:
        if len(block) <= max_chars:
            return [block]
        # Спочатку пробуємо по рядках
        lines = block.splitlines(keepends=True)
        if len(lines) > 1:
            sub_chunks: list[str] = []
            cur = ""
            for ln in lines:
                if len(ln) > max_chars:
                    if cur.strip():
                        sub_chunks.append(cur.strip())
                        cur = ""
                    # Наддовгий рядок ріжемо по межах речень
                    sentences = re.split(r"(?<=[.!?])\s+", ln)
                    sent_buf = ""
                    for sent in sentences:
                        if len(sent) > max_chars:
                            if sent_buf.strip():
                                sub_chunks.append(sent_buf.strip())
                                sent_buf = ""
                            for i in range(0, len(sent), max_chars):
                                piece = sent[i : i + max_chars].strip()
                                if piece:
                                    sub_chunks.append(piece)
                        elif len(sent_buf) + len(sent) + 1 > max_chars:
                            if sent_buf.strip():
                                sub_chunks.append(sent_buf.strip())
                            sent_buf = sent
                        else:
                            sent_buf = f"{sent_buf} {sent}".strip() if sent_buf else sent
                    if sent_buf.strip():
                        sub_chunks.append(sent_buf.strip())
                elif len(cur) + len(ln) > max_chars:
                    if cur.strip():
                        sub_chunks.append(cur.strip())
                    cur = ln
                else:
                    cur += ln
            if cur.strip():
                sub_chunks.append(cur.strip())
            return sub_chunks

        # Один суцільний блок без переносів — ріжемо по реченнях
        sentences = re.split(r"(?<=[.!?])\s+", block)
        out: list[str] = []
        buf = ""
        for sent in sentences:
            if len(sent) > max_chars:
                if buf.strip():
                    out.append(buf.strip())
                    buf = ""
                for i in range(0, len(sent), max_chars):
                    piece = sent[i : i + max_chars].strip()
                    if piece:
                        out.append(piece)
            elif len(buf) + len(sent) + 1 > max_chars:
                if buf.strip():
                    out.append(buf.strip())
                buf = sent
            else:
                buf = f"{buf} {sent}".strip() if buf else sent
        if buf.strip():
            out.append(buf.strip())
        return out

    card_blocks = _split_into_card_blocks(cleaned)
    blocks = card_blocks if card_blocks is not None else re.split(r"\n\s*\n", cleaned)
    separator = "\n\n---\n\n" if card_blocks is not None else "\n\n"
    chunks: list[str] = []
    current = ""

    for para in blocks:
        p = para.strip()
        if not p:
            continue
        if len(p) > max_chars:
            if current:
                chunks.append(current)
                current = ""
            chunks.extend(_split_oversized_block(p))
            continue

        candidate = f"{current}{separator}{p}" if current else p
        if len(candidate) > max_chars:
            if current:
                chunks.append(current)
            current = p
        else:
            current = candidate

    if current:
        chunks.append(current)
    return chunks


def get_high_rpd_chain(
    user_chain: list[dict[str, Any]] | list[str] | None = None,
) -> list[dict[str, Any]]:
    """Повертає high-RPD ланцюг (flash-lite з 500 RPD) без 20/день моделей і без Gemma 4."""
    base = get_model_chain_for_mode("universal", user_chain=user_chain)
    lite = [m for m in base if "flash-lite" in m.lower() and not is_gemma_model(m)]
    if lite:
        return [{"name": m, "enabled": True} for m in lite]
    safe = [m for m in base if not is_gemma_model(m)]
    return [{"name": m, "enabled": True} for m in (safe or base)]


def _get_finish_reason(monitor: Any, user_id: str | None) -> str:
    getter = getattr(monitor, "get_user_finish_reason", None)
    if callable(getter):
        return str(getter(user_id) or "")
    return str(getattr(monitor, "last_finish_reason", "") or "")


def _card_dedup_key(card_obj: Any, primary_field: str | None = None) -> str:
    if not isinstance(card_obj, dict):
        return ""
    fields = card_obj.get("fields") if isinstance(card_obj.get("fields"), dict) else card_obj
    if not isinstance(fields, dict) or not fields:
        return ""
    val = fields.get(primary_field) if primary_field and primary_field in fields else next(iter(fields.values()), "")
    return re.sub(r"\s+", " ", str(val or "").strip().lower())


def _merge_parsed_cards(
    parsed: dict[str, Any] | None,
    collected: list[dict[str, Any]],
    seen_keys: set[str],
    meta: dict[str, Any],
) -> tuple[int, list[str]]:
    if not parsed or not isinstance(parsed.get("cards"), list):
        return 0, []

    if not meta.get("deck_name") and parsed.get("deck_name"):
        meta["deck_name"] = parsed["deck_name"]
    if not meta.get("model") and isinstance(parsed.get("model"), dict) and parsed["model"].get("fields"):
        meta["model"] = parsed["model"]

    fields_list = (meta.get("model") or {}).get("fields") or []
    primary_field = fields_list[0] if fields_list else None

    added = 0
    new_keys: list[str] = []
    for card in parsed["cards"]:
        if isinstance(card, list) and fields_list:
            card = {
                "fields": {
                    fname: str(card[i] if i < len(card) and card[i] is not None else "")
                    for i, fname in enumerate(fields_list)
                }
            }
        if not isinstance(card, dict):
            continue
        key = _card_dedup_key(card, primary_field=primary_field)
        if not key or key in seen_keys:
            continue
        seen_keys.add(key)
        collected.append(card)
        new_keys.append(key)
        added += 1
    return added, new_keys


def _filter_unconverted_blocks(chunk_blocks: list[str] | None, chunk_keys: list[str], fallback_text: str) -> str:
    if not chunk_blocks or not chunk_keys:
        return fallback_text
    patterns = [re.compile(rf"(?<!\w){re.escape(k)}(?!\w)") for k in chunk_keys if k]
    if not patterns:
        return fallback_text
    remaining: list[str] = []
    for block in chunk_blocks:
        norm_block = re.sub(r"\s+", " ", block.strip().lower())
        if not any(p.search(norm_block) for p in patterns):
            remaining.append(block)
    return "\n---\n".join(remaining) if remaining else fallback_text


async def generate_cards_with_chunking_and_continuation(
    *,
    message: str,
    history_list: list[dict[str, Any]],
    file_bytes: bytes | None,
    mime_type: str | None,
    style_name: str,
    style_css: str,
    user_id: str | None,
    last_cards: list[dict[str, Any]] | None,
    ask_fn: Callable[..., Awaitable[str]],
    monitor: Any,
    cancel_event: asyncio.Event | None = None,
    user_chain: list[dict[str, Any]] | list[str] | None = None,
) -> str:
    """Генерує картки з автоматичним чанкінгом великих текстів і дозапитом при обрізанні (MAX_TOKENS)."""
    requested_count = extract_requested_card_count(message)
    large_text = is_large_text_file(file_bytes, mime_type)
    needs_multi_pass = large_text or (
        requested_count is not None and requested_count >= LARGE_CARD_REQUEST_THRESHOLD
    )

    def _check_cancelled() -> None:
        if (cancel_event and cancel_event.is_set()) or (
            user_id and getattr(monitor, "is_user_cancelled", None) and monitor.is_user_cancelled(user_id)
        ):
            raise asyncio.CancelledError("Генерацію скасовано користувачем")

    effective_chain = user_chain if user_chain else (get_high_rpd_chain(None) if needs_multi_pass else None)

    collected: list[dict[str, Any]] = []
    seen_keys: set[str] = set()
    ordered_keys: list[str] = []
    meta: dict[str, Any] = {}
    last_raw_reply = ""

    if large_text and file_bytes is not None:
        raw_text = file_bytes.decode("utf-8", errors="replace")
        chunks = split_text_into_chunks(raw_text, max_chars=DEFAULT_CHUNK_MAX_CHARS)
        total_chunks = max(1, len(chunks))
        per_chunk_target = (
            max(1, round(requested_count / total_chunks)) if requested_count else None
        )

        for idx, chunk_text in enumerate(chunks):
            _check_cancelled()
            monitor.step_description = (
                f"Генерація частини {idx + 1}/{total_chunks} · зібрано {len(collected)} карток"
            )
            monitor.log_event(monitor.step_description, level="info")

            recent_keys = ordered_keys[-40:]
            chunk_hint = f"Орієнтовно створи ~{per_chunk_target} карток із цієї частини. " if per_chunk_target else ""
            dedup_hint = (
                f"Уже створено такі теми/терміни (не дублюй їх): {json.dumps(recent_keys, ensure_ascii=False)}. "
                if recent_keys
                else ""
            )
            chunk_prompt = (
                f"{message}\n\n"
                f"[ЧАСТИНА ФАЙЛУ {idx + 1} З {total_chunks}]\n"
                f"{chunk_hint}{dedup_hint}"
                "Поверни ТІЛЬКИ валідний JSON у форматі deck_name + model + cards.\n\n"
                f"{chunk_text}"
            )
            reply = await ask_fn(
                prompt_text=chunk_prompt,
                history_list=history_list if idx == 0 else [],
                file_bytes=None,
                mime_type=None,
                style_name=style_name,
                style_css=style_css if idx == 0 else "",
                user_id=user_id,
                brain_mode="universal",
                last_cards=last_cards if idx == 0 else None,
                user_chain=effective_chain,
            )
            last_raw_reply = reply
            parsed = parse_reply(reply)
            chunk_added, chunk_keys = _merge_parsed_cards(parsed, collected, seen_keys, meta)
            ordered_keys.extend(chunk_keys)

            # Дозапит пропущених карток у межах поточного чанка (тільки неконвертовані блоки, макс. 2 спроби)
            chunk_blocks = _split_into_card_blocks(chunk_text)
            chunk_expected = len(chunk_blocks) if chunk_blocks else per_chunk_target
            for chunk_cont in range(1, 3):
                hit_max_tokens = _get_finish_reason(monitor, user_id) == "MAX_TOKENS"
                under_chunk_target = (
                    chunk_expected is not None
                    and chunk_expected >= 4
                    and chunk_added < int(chunk_expected * 0.85)
                )
                if not (hit_max_tokens or under_chunk_target):
                    break

                _check_cancelled()
                monitor.step_description = (
                    f"Дозапит частини {idx + 1}/{total_chunks} (спроба {chunk_cont}) · зібрано {len(collected)} карток"
                )
                monitor.log_event(monitor.step_description, level="info")

                existing_for_chunk = chunk_keys[-50:] if chunk_keys else ordered_keys[-40:]
                cont_source = _filter_unconverted_blocks(chunk_blocks, chunk_keys, chunk_text)
                cont_chunk_prompt = (
                    f"{message}\n\n"
                    f"[ПРОДОВЖЕННЯ ЧАСТИНИ {idx + 1} З {total_chunks}]\n"
                    f"Із цієї частини вже зібрано {chunk_added} карток: {json.dumps(existing_for_chunk, ensure_ascii=False)}.\n"
                    "Згенеруй РЕШТУ карток із ЦЬОГО САМОГО фрагмента, які ще не увійшли до списку вище. "
                    "НЕ повторюй уже створені картки. Поверни ТІЛЬКИ валідний JSON (deck_name, model, cards).\n\n"
                    f"{cont_source}"
                )
                cont_reply = await ask_fn(
                    prompt_text=cont_chunk_prompt,
                    history_list=[],
                    file_bytes=None,
                    mime_type=None,
                    style_name=style_name,
                    style_css="",
                    user_id=user_id,
                    brain_mode="universal",
                    last_cards=None,
                    user_chain=effective_chain,
                )
                cont_parsed = parse_reply(cont_reply)
                extra_added, extra_keys = _merge_parsed_cards(cont_parsed, collected, seen_keys, meta)
                chunk_added += extra_added
                chunk_keys.extend(extra_keys)
                ordered_keys.extend(extra_keys)
                if extra_added == 0:
                    break
    else:
        _check_cancelled()
        reply = await ask_fn(
            prompt_text=message,
            history_list=history_list,
            file_bytes=file_bytes,
            mime_type=mime_type,
            style_name=style_name,
            style_css=style_css,
            user_id=user_id,
            brain_mode="universal",
            last_cards=last_cards,
            user_chain=effective_chain,
        )
        last_raw_reply = reply
        parsed = parse_reply(reply)
        if not parsed or not parsed.get("cards"):
            return reply
        _, initial_keys = _merge_parsed_cards(parsed, collected, seen_keys, meta)
        ordered_keys.extend(initial_keys)

    # Дозапит, якщо відповідь обрізано (MAX_TOKENS) або карток менше за замовлену кількість
    # Для large_text кожен чанк уже пройшов власні дозапити з повним текстом фрагмента;
    # глобальний дозапит без вихідного тексту змушував би модель вигадувати картки.
    if not large_text:
        for cont_idx in range(1, MAX_CONTINUATION_PASSES + 1):
            hit_max_tokens = _get_finish_reason(monitor, user_id) == "MAX_TOKENS"
            under_target = (
                requested_count is not None
                and len(collected) > 0
                and len(collected) < int(requested_count * 0.9)
            )
            if not (hit_max_tokens or under_target):
                break

            _check_cancelled()
            remaining = max(1, (requested_count - len(collected)) if requested_count else 30)
            monitor.step_description = (
                f"Дозапит {cont_idx}/{MAX_CONTINUATION_PASSES} · зібрано {len(collected)} карток"
            )
            monitor.log_event(monitor.step_description, level="info")

            recent_keys = ordered_keys[-50:]
            cont_prompt = (
                f"Початковий запит: {message}\n\n"
                f"Продовжи генерацію карток з наступних тем/термінів, які ще не охоплені. "
                f"Потрібно ще приблизно {remaining} карток. "
                f"Уже створено ({len(ordered_keys)}): {json.dumps(recent_keys, ensure_ascii=False)}.\n"
                "НЕ повторюй уже створені картки. Поверни ТІЛЬКИ чистий JSON (deck_name, model, cards)."
            )
            cont_reply = await ask_fn(
                prompt_text=cont_prompt,
                history_list=history_list,
                file_bytes=file_bytes,
                mime_type=mime_type,
                style_name=style_name,
                style_css=style_css,
                user_id=user_id,
                brain_mode="universal",
                last_cards=None,
                user_chain=effective_chain,
            )
            cont_parsed = parse_reply(cont_reply)
            added, extra_keys = _merge_parsed_cards(cont_parsed, collected, seen_keys, meta)
            ordered_keys.extend(extra_keys)
            if added == 0:
                break

    if not collected:
        return last_raw_reply

    if requested_count is not None and len(collected) > requested_count:
        collected = collected[:requested_count]

    final_payload = {
        "deck_name": meta.get("deck_name") or "Нова колода",
        "model": meta.get("model") or {"name": "AnkiDeck", "fields": ["Питання", "Відповідь"], "css": "", "templates": []},
        "cards": collected,
    }
    monitor.step_description = f"Готово · зібрано {len(collected)} карток"
    return json.dumps(final_payload, ensure_ascii=False)
