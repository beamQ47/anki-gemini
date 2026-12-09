"""Бібліотека стилів акаунту."""

import asyncio

from fastapi import APIRouter, Depends, File, HTTPException, UploadFile

import db as database
from api.dependencies import current_user_id
from api.schemas import RollbackRequest, StyleProposalApplyRequest, StyleSaveRequest
from observability import record_deck_operation
from services.style_media import (
    MAX_STYLE_BG_BYTES,
    apply_style_background_css,
    delete_style_media_file,
    extract_style_media_filenames,
    remove_style_background_css,
    save_uploaded_style_background,
)

router = APIRouter()


@router.get("/api/styles")
async def list_styles(user_id: str = Depends(current_user_id)) -> dict[str, list[database.StyleJson]]:
    record_deck_operation("style_read", "success")
    return {"styles": await database.list_styles(user_id)}


@router.post("/api/styles", status_code=201)
async def save_style(req: StyleSaveRequest, user_id: str = Depends(current_user_id)) -> database.StyleJson:
    style = await database.create_style(
        user_id, req.id, req.name, req.css, req.front_html, req.back_html
    )
    if not style:
        record_deck_operation("style_create", "error")
        raise HTTPException(status_code=403, detail="Не вдалося зберегти стиль")
    record_deck_operation("style_create", "success")
    return style


@router.put("/api/styles/{style_id}")
async def edit_style(style_id: str, req: StyleSaveRequest,
                     user_id: str = Depends(current_user_id)) -> database.StyleJson:
    style = await database.update_style(
        user_id, style_id, req.name, req.css, req.front_html, req.back_html
    )
    if not style:
        record_deck_operation("style_update", "not_found")
        raise HTTPException(status_code=404, detail="Стиль не знайдено")
    record_deck_operation("style_update", "success")
    return style


@router.delete("/api/styles/{style_id}")
async def remove_style(style_id: str, user_id: str = Depends(current_user_id)) -> dict[str, bool]:
    if not await database.delete_style(user_id, style_id):
        record_deck_operation("style_delete", "not_found")
        raise HTTPException(status_code=404, detail="Стиль не знайдено")
    record_deck_operation("style_delete", "success")
    return {"deleted": True}


@router.post("/api/styles/{style_id}/apply-proposal")
async def apply_style_proposal_endpoint(
    style_id: str,
    req: StyleProposalApplyRequest,
    user_id: str = Depends(current_user_id),
) -> dict[str, object]:
    result = await database.apply_style_proposal(
        user_id=user_id,
        style_id=style_id,
        new_css=req.css,
        new_name=req.name,
        summary=req.summary,
        deck_id=req.deck_id,
        qfmt=req.qfmt,
        afmt=req.afmt,
        front_html=req.front_html,
        back_html=req.back_html,
    )
    if not result:
        record_deck_operation("style_update", "not_found")
        raise HTTPException(status_code=404, detail="Стиль не знайдено")
    record_deck_operation("style_update", "success")
    return result


@router.post("/api/styles/{style_id}/rollback")
async def rollback_style_endpoint(
    style_id: str,
    req: RollbackRequest | None = None,
    user_id: str = Depends(current_user_id),
) -> dict[str, object]:
    version_id = req.version_id if req else None
    result = await database.rollback_style(user_id=user_id, style_id=style_id, version_id=version_id)
    if not result:
        raise HTTPException(status_code=404, detail="Попередню версію стилю не знайдено")
    record_deck_operation("style_update", "success")
    return result


@router.post("/api/styles/{style_id}/background")
async def upload_style_background(
    style_id: str,
    file: UploadFile = File(...),
    user_id: str = Depends(current_user_id),
) -> dict[str, object]:
    """Завантажує фонове зображення користувача (PNG/JPG/WEBP до 5 МБ) і додає його до CSS стилю."""
    styles = await database.list_styles(user_id)
    target = next((s for s in styles if s.get("id") == style_id), None)
    if not target:
        raise HTTPException(status_code=404, detail="Стиль не знайдено")

    raw = await file.read(MAX_STYLE_BG_BYTES + 1)
    if len(raw) > MAX_STYLE_BG_BYTES:
        raise HTTPException(status_code=413, detail="Розмір фону перевищує 5 МБ")

    try:
        new_fname, media_url = await asyncio.to_thread(
            save_uploaded_style_background,
            raw,
            content_type=file.content_type,
            filename=file.filename,
            user_id=user_id,
        )
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc

    old_css = str(target.get("css") or "")
    old_files = extract_style_media_filenames(css=old_css, user_id=user_id)
    new_css = apply_style_background_css(old_css, media_url)
    result = await database.apply_style_proposal(
        user_id=user_id,
        style_id=style_id,
        new_css=new_css,
        summary="Завантажено фонове зображення стилю",
    )
    if not result:
        await asyncio.to_thread(delete_style_media_file, new_fname, user_id)
        raise HTTPException(status_code=404, detail="Стиль не знайдено")

    other_refs = {
        fname
        for st in styles
        if st.get("id") != style_id
        for fname in extract_style_media_filenames(css=str(st.get("css") or ""), user_id=user_id)
    }
    for old_fname in old_files:
        if old_fname != new_fname and old_fname not in other_refs:
            await asyncio.to_thread(delete_style_media_file, old_fname, user_id)

    record_deck_operation("style_update", "success")
    return {
        "url": media_url,
        "style": result["style"],
        "version_id": result.get("version_id"),
    }


@router.delete("/api/styles/{style_id}/background")
async def delete_style_background(
    style_id: str,
    user_id: str = Depends(current_user_id),
) -> dict[str, object]:
    """Прибирає користувацьке фонове зображення з CSS стилю зі збереженням версії."""
    styles = await database.list_styles(user_id)
    target = next((s for s in styles if s.get("id") == style_id), None)
    if not target:
        raise HTTPException(status_code=404, detail="Стиль не знайдено")

    old_css = str(target.get("css") or "")
    old_files = extract_style_media_filenames(css=old_css, user_id=user_id)
    new_css = remove_style_background_css(old_css)
    result = await database.apply_style_proposal(
        user_id=user_id,
        style_id=style_id,
        new_css=new_css,
        summary="Видалено фонове зображення стилю",
    )
    if not result:
        raise HTTPException(status_code=404, detail="Стиль не знайдено")

    other_refs = {
        fname
        for st in styles
        if st.get("id") != style_id
        for fname in extract_style_media_filenames(css=str(st.get("css") or ""), user_id=user_id)
    }
    for old_fname in old_files:
        if old_fname not in other_refs:
            await asyncio.to_thread(delete_style_media_file, old_fname, user_id)

    record_deck_operation("style_update", "success")
    return {
        "style": result["style"],
        "version_id": result.get("version_id"),
    }
