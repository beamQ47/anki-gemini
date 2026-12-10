"""Чат, генерація карток і фонові задачі."""

import asyncio
import json
from typing import Annotated, Any

from fastapi import APIRouter, Depends, File, Form, HTTPException, UploadFile

import db as database
from api.dependencies import current_user_id
from services import billing as billing_service
from services.card_import_mode import run_import_mode
from services.chunked_cards import generate_cards_with_chunking_and_continuation
from services.css import build_card_templates
from services.deck_editor import run_deck_brain
from services.gemini import (
    MAX_STYLE_CSS_CHARS,
    SUPPORTED_LABEL,
    ask_ai,
    resolve_mime_type,
)
from services.json_repair import normalize_cards_for_frontend, parse_reply
from services.plans import get_plan_limits
from services.process_monitor import get_monitor
from services.rate_limit import get_chat_rate_limiter
from services.style_editor import run_style_brain

router = APIRouter()


@router.post("/api/chat")
async def chat_endpoint(
    message: Annotated[str, Form()],
    history: Annotated[str, Form()] = "[]",
    style_name: Annotated[str, Form()] = "",
    style_css: Annotated[str, Form()] = "",
    brain_mode: Annotated[str, Form()] = "universal",
    target_style_id: Annotated[str, Form()] = "",
    target_deck_id: Annotated[str, Form()] = "",
    last_cards: Annotated[str, Form()] = "",
    chat_id: Annotated[str, Form()] = "",
    job_id: Annotated[str, Form()] = "",
    ui_lang: Annotated[str, Form()] = "uk",
    document: Annotated[UploadFile | None, File()] = None,
    user_id: str = Depends(current_user_id),
) -> dict[str, Any]:
    """Генерація карток/конспектів або точкове AI-редагування стилів та колод у фоновій задачі."""
    normalized_ui_lang = "en" if (ui_lang or "").strip().lower().startswith("en") else "uk"
    sub = await billing_service.get_effective_subscription(user_id)
    effective_plan = "pro" if sub.get("plan") == "pro" else "free"
    plan_limits = get_plan_limits(effective_plan)

    allowed, retry_after = get_chat_rate_limiter().check_and_record(
        user_id,
        per_minute=plan_limits.per_minute_limit,
        per_day=plan_limits.daily_limit,
    )
    if not allowed:
        raise HTTPException(
            status_code=429,
            detail=f"Перевищено ліміт запитів. Спробуй знову через {retry_after} с.",
            headers={"Retry-After": str(retry_after)},
        )

    mode = (brain_mode or "universal").strip().lower()
    if mode not in ("universal", "style", "deck", "import"):
        raise HTTPException(status_code=422, detail=f"Невідомий brain_mode: {brain_mode}")

    # Валідація вхідних даних до старту фонової задачі
    style_obj: dict[str, Any] | None = None
    deck_row_for_mode: dict[str, Any] | None = None
    history_list: list[dict[str, Any]] = []
    parsed_last_cards: list[dict[str, Any]] | None = None
    file_bytes: bytes | None = None
    file_name: str | None = None
    mime_type: str | None = None
    chosen_css = (style_css or "").strip()[:MAX_STYLE_CSS_CHARS]

    if mode == "style":
        if not target_style_id.strip():
            raise HTTPException(status_code=400, detail="Потрібно вказати target_style_id для режиму style")
        style_row = await database.get_style(user_id, target_style_id.strip())
        if not style_row:
            raise HTTPException(status_code=404, detail="Стиль не знайдено")

        fields = ["Question", "Answer"] if normalized_ui_lang == "en" else ["Питання", "Відповідь"]
        templates = build_card_templates(fields)
        if target_deck_id.strip():
            deck_row = await database.get_deck(user_id, target_deck_id.strip())
            if deck_row:
                fields = deck_row.get("fieldNames") or fields
                templates = deck_row.get("templates") or build_card_templates(fields)

        first_tpl = templates[0] if templates else {}
        style_obj = {
            "id": style_row["id"],
            "name": style_row["name"],
            "css": style_row.get("css") or "",
            "front_html": style_row.get("frontHtml") or "",
            "back_html": style_row.get("backHtml") or "",
            "fields": fields,
            "qfmt": first_tpl.get("qfmt", ""),
            "afmt": first_tpl.get("afmt", ""),
        }
    elif mode == "deck":
        if not target_deck_id.strip():
            raise HTTPException(status_code=400, detail="Потрібно вказати target_deck_id для режиму deck")
        deck_row_for_mode = await database.get_deck(user_id, target_deck_id.strip())
        if not deck_row_for_mode:
            raise HTTPException(status_code=404, detail="Колоду не знайдено")
    else:
        try:
            history_list = json.loads(history)
        except json.JSONDecodeError:
            history_list = []

        if last_cards.strip():
            try:
                raw_lc = json.loads(last_cards)
                if isinstance(raw_lc, list):
                    parsed_last_cards = [c for c in raw_lc if isinstance(c, dict)]
            except json.JSONDecodeError:
                parsed_last_cards = None

        if document and document.filename:
            file_name = document.filename
            mime_type = resolve_mime_type(document)  # type: ignore[arg-type]
            if mime_type is None:
                raise HTTPException(
                    status_code=400,
                    detail=f"Файл «{document.filename}» модель не прочитає. "
                           f"Підтримуються: {SUPPORTED_LABEL}.",
                )
            file_bytes = await document.read(plan_limits.max_upload_bytes + 1)
            if len(file_bytes) > plan_limits.max_upload_bytes:
                raise HTTPException(
                    status_code=413,
                    detail={
                        "code": "file_too_large",
                        "message": (
                            f"Файл завеликий для тарифу {effective_plan.capitalize()}: "
                            f"максимум {plan_limits.max_upload_mb} МБ."
                        ),
                        "max_mb": plan_limits.max_upload_mb,
                        "plan": effective_plan,
                    },
                )

        if mode == "import" and target_style_id.strip():
            style_row = await database.get_style(user_id, target_style_id.strip())
            if style_row:
                style_obj = {
                    "id": style_row["id"],
                    "name": style_row["name"],
                    "css": style_row.get("css") or "",
                    "frontHtml": style_row.get("frontHtml") or "",
                    "backHtml": style_row.get("backHtml") or "",
                }

    _, reserved_period_key = await billing_service.check_and_reserve_generation(user_id)

    monitor = get_monitor()
    job = monitor.create_job(
        user_id=user_id,
        chat_id=chat_id.strip(),
        brain_mode=mode,
        prompt_preview=message,
        job_id=job_id or None,
    )
    current_job_id = job["job_id"]
    cancel_event = job.get("cancel_event")

    cached_user_chain: list[dict[str, Any]] | None = None
    chain_resolved = False

    async def _ask_with_cancel(*args: Any, **kwargs: Any) -> str:
        kwargs.setdefault("cancel_event", cancel_event)
        kwargs.setdefault("ui_lang", normalized_ui_lang)
        if chain_resolved and cached_user_chain is not None and kwargs.get("user_chain") is None:
            kwargs["user_chain"] = cached_user_chain
        return await ask_ai(*args, **kwargs)

    async def _execute_job() -> dict[str, Any]:
        nonlocal cached_user_chain, chain_resolved
        bg_task = asyncio.current_task()
        if bg_task:
            monitor.start_generation(user_id, message, bg_task)

        try:
            try:
                raw_chain = await database.get_user_model_chain(user_id, brain_mode=mode)
                cached_user_chain = raw_chain if raw_chain is not None else []
                chain_resolved = True
            except Exception:
                cached_user_chain = None
                chain_resolved = False
            payload: dict[str, Any]
            if mode == "style" and style_obj is not None:
                result = await run_style_brain(message, style_obj, _ask_with_cancel, user_id=user_id)
                payload = {
                    "job_id": current_job_id,
                    "reply": result["reply"],
                    "thoughts": monitor.get_user_thoughts(user_id),
                    "model_used": monitor.get_user_model(user_id),
                    "cards": [],
                    "model": {},
                    "style_proposal": result.get("style_proposal"),
                }
            elif mode == "deck" and deck_row_for_mode is not None:
                result = await run_deck_brain(
                    message,
                    deck_row_for_mode,
                    _ask_with_cancel,
                    monitor=monitor,
                    user_id=user_id,
                )
                payload = {
                    "job_id": current_job_id,
                    "reply": result["reply"],
                    "thoughts": monitor.get_user_thoughts(user_id),
                    "model_used": monitor.get_user_model(user_id),
                    "cards": [],
                    "model": {},
                    "deck_proposal": result.get("deck_proposal"),
                }
            elif mode == "import":
                import_res = await run_import_mode(
                    message=message,
                    file_bytes=file_bytes,
                    filename=file_name,
                    mime_type=mime_type,
                    style_obj=style_obj,
                    style_name=style_name,
                    style_css=chosen_css,
                    user_id=user_id,
                    ask_fn=_ask_with_cancel,
                    monitor=monitor,
                    cancel_event=cancel_event,
                    user_chain=cached_user_chain,
                )
                payload = {
                    "job_id": current_job_id,
                    "reply": import_res["reply"],
                    "thoughts": monitor.get_user_thoughts(user_id),
                    "model_used": monitor.get_user_model(user_id),
                    "cards": import_res["cards"],
                    "model": import_res["model"],
                }
            else:
                reply_text = await generate_cards_with_chunking_and_continuation(
                    message=message,
                    history_list=history_list,
                    file_bytes=file_bytes,
                    mime_type=mime_type,
                    style_name=style_name,
                    style_css=chosen_css,
                    user_id=user_id,
                    last_cards=parsed_last_cards,
                    ask_fn=_ask_with_cancel,
                    monitor=monitor,
                    cancel_event=cancel_event,
                    user_chain=cached_user_chain,
                )
                cards_json = parse_reply(reply_text)
                cards_list = normalize_cards_for_frontend(cards_json) if cards_json else []
                model = cards_json.get("model", {}) if cards_json else {}
                generated_css = model.get("css", "") or ""
                payload = {
                    "job_id": current_job_id,
                    "reply": reply_text,
                    "thoughts": monitor.get_user_thoughts(user_id),
                    "model_used": monitor.get_user_model(user_id),
                    "cards": cards_list,
                    "model": {
                        "deck_name": cards_json.get("deck_name", "") if cards_json else "",
                        "field_names": model.get("fields", []),
                        "css": chosen_css or generated_css,
                        "templates": model.get("templates", []),
                    },
                }

            user_thoughts = monitor.get_user_thoughts(user_id)
            user_model = monitor.get_user_model(user_id)
            user_latency = monitor.get_user_latency_ms(user_id)
            monitor.complete_job(current_job_id, payload, thoughts=user_thoughts)
            if bg_task:
                monitor.end_generation(
                    user_id,
                    bg_task,
                    success=True,
                    model=user_model,
                    latency_ms=user_latency,
                )
            return payload
        except asyncio.CancelledError:
            await billing_service.refund_generation(user_id, reserved_period_key)
            monitor.cancel_job(user_id, current_job_id)
            if bg_task:
                monitor.end_generation(user_id, bg_task, success=False)
            raise
        except Exception as e:
            await billing_service.refund_generation(user_id, reserved_period_key)
            monitor.fail_job(current_job_id, str(e))
            if bg_task:
                monitor.end_generation(user_id, bg_task, success=False)
            raise

    task = asyncio.create_task(_execute_job())
    monitor.attach_job_task(current_job_id, task)

    try:
        return await asyncio.shield(task)
    except asyncio.CancelledError:
        if task.cancelled() or monitor.is_user_cancelled(user_id):
            raise HTTPException(status_code=499, detail="Генерацію скасовано користувачем")
        # Клієнт відключився (наприклад F5): фонова задача продовжує роботу на сервері
        raise HTTPException(status_code=499, detail="Клієнт відключився, задача продовжується у фоні")
    except HTTPException:
        raise
    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))


@router.get("/api/chat/jobs/{job_id}")
async def get_chat_job_endpoint(
    job_id: str,
    user_id: str = Depends(current_user_id),
) -> dict[str, Any]:
    """Отримати стан або готовий результат фонової задачі генерації."""
    monitor = get_monitor()
    job = monitor.get_job(job_id, user_id=user_id)
    if not job:
        raise HTTPException(status_code=404, detail="Задачу генерації не знайдено або термін зберігання вичерпано")
    return job


@router.post("/api/chat/cancel")
async def cancel_chat_endpoint(user_id: str = Depends(current_user_id)) -> dict[str, str]:
    """Переривання поточної генерації користувача."""
    monitor = get_monitor()
    cancelled = monitor.cancel_job(user_id)
    return {"status": "cancelled" if cancelled else "idle", "message": "Генерацію зупинено"}
