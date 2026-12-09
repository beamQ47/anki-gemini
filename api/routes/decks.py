"""CRUD для колод, експорт .apkg, ієрархія."""

import os
import tempfile
import uuid

import genanki
from fastapi import APIRouter, Depends, HTTPException
from fastapi.responses import FileResponse
from starlette.background import BackgroundTask

import db as database
from api.dependencies import current_user_id
from api.schemas import (
    CardsReplaceRequest,
    DeckApplyOpsRequest,
    DeckExportRequest,
    DeckMoveRequest,
    DeckSaveRequest,
    RollbackRequest,
)
from observability import record_deck_operation
from services.anki_export import (
    build_ancestor_decks,
    build_anki_deck,
    build_subtree_package,
    remove_quietly,
)
from services.style_media import collect_style_media_paths

router = APIRouter()


@router.get("/api/decks")
async def list_decks(user_id: str = Depends(current_user_id)) -> dict[str, list[database.DeckJson]]:
    record_deck_operation("read", "success")
    return {"decks": await database.list_decks(user_id)}


@router.get("/api/decks/{deck_id}")
async def get_deck(deck_id: str, user_id: str = Depends(current_user_id)) -> database.DeckJson:
    deck = await database.get_deck(user_id, deck_id)
    if not deck:
        record_deck_operation("read", "not_found")
        raise HTTPException(status_code=404, detail="Колоду не знайдено")
    record_deck_operation("read", "success")
    return deck


@router.post("/api/decks", status_code=201)
async def save_deck(req: DeckSaveRequest, user_id: str = Depends(current_user_id)) -> database.DeckJson:
    deck = await database.create_deck(
        user_id, req.id, req.title, req.field_names, req.css, req.templates, req.parent_id,
        styles=req.styles, style_id=req.style_id,
    )
    if not deck:
        record_deck_operation("create", "error")
        raise HTTPException(status_code=403, detail="Не вдалося зберегти колоду")
    record_deck_operation("create", "success")
    return deck


@router.put("/api/decks/{deck_id}")
async def edit_deck(deck_id: str, req: DeckSaveRequest, user_id: str = Depends(current_user_id)) -> database.DeckJson:
    # Поле, якого немає в запиті, не має очищати вже вибраний стиль
    style_id = req.style_id if "style_id" in req.model_fields_set else database.UNSET
    deck = await database.update_deck(
        user_id, deck_id, req.title, req.field_names, req.css, req.templates, req.parent_id,
        styles=req.styles, style_id=style_id,
    )
    if not deck:
        record_deck_operation("update", "not_found")
        raise HTTPException(status_code=404, detail="Колоду не знайдено")
    record_deck_operation("update", "success")
    return deck


@router.patch("/api/decks/{deck_id}/parent")
async def move_deck(deck_id: str, req: DeckMoveRequest, user_id: str = Depends(current_user_id)) -> database.DeckJson:
    """Перенесення колоди в іншу гілку. Нащадки їдуть за нею автоматично."""
    deck = await database.move_deck(user_id, deck_id, req.parent_id)
    if not deck:
        record_deck_operation("move", "not_found")
        raise HTTPException(status_code=404, detail="Колоду не знайдено")
    record_deck_operation("move", "success")
    return deck


@router.get("/api/decks/{deck_id}/descendants")
async def deck_descendants_count(deck_id: str, user_id: str = Depends(current_user_id)) -> dict[str, int]:
    """Скільки колод зникне разом із цією — щоб попередити перед видаленням."""
    if not await database.get_deck(user_id, deck_id):
        record_deck_operation("read", "not_found")
        raise HTTPException(status_code=404, detail="Колоду не знайдено")
    record_deck_operation("read", "success")
    return {"descendants": await database.count_descendants(user_id, deck_id)}


@router.delete("/api/decks/{deck_id}")
async def remove_deck(deck_id: str, user_id: str = Depends(current_user_id)) -> dict[str, bool]:
    if not await database.delete_deck(user_id, deck_id):
        record_deck_operation("delete", "not_found")
        raise HTTPException(status_code=404, detail="Колоду не знайдено")
    record_deck_operation("delete", "success")
    return {"deleted": True}


@router.put("/api/decks/{deck_id}/cards")
async def replace_deck_cards(deck_id: str, req: CardsReplaceRequest,
                            user_id: str = Depends(current_user_id)) -> dict[str, list[database.NoteJson]]:
    """Повна заміна карток — так само, як Anki очікує отримати колоду."""
    missing = [c.id for c in req.cards if not c.id]
    if missing:
        record_deck_operation("replace_cards", "error")
        raise HTTPException(
            status_code=422,
            detail="Картки без id неможливо зберегти стабільно — оновіть редактор",
        )
    result = await database.replace_notes(user_id, deck_id, [c.model_dump() for c in req.cards])
    if result is None:
        record_deck_operation("replace_cards", "not_found")
        raise HTTPException(status_code=404, detail="Колоду не знайдено")
    record_deck_operation("replace_cards", "success")
    return result


@router.post("/api/export-deck")
async def export_deck_endpoint(req: DeckExportRequest,
                               user_id: str = Depends(current_user_id)) -> FileResponse:
    """Збірка .apkg у пам'яті й віддача файлом."""
    ancestors = req.normalized_ancestors()

    has_subtree_cards = any(node.cards for node in req.subtree or [])
    if not req.cards and not has_subtree_cards:
        record_deck_operation("export", "error")
        raise HTTPException(status_code=400, detail="Список карток порожній")

    async def _resolve_style_shells(style_id: str | None, fh: str, bh: str, css_val: str, sname: str | None):
        if not style_id or (fh and bh):
            return fh, bh, css_val, sname
        try:
            st = await database.get_style(user_id, style_id)
        except Exception:
            st = None
        if not st:
            return fh, bh, css_val, sname
        return (
            fh or st.get("frontHtml") or "",
            bh or st.get("backHtml") or "",
            css_val or st.get("css") or "",
            sname or st.get("name"),
        )

    root_front_html, root_back_html, root_css, root_style_name = await _resolve_style_shells(
        req.style_id, req.front_html, req.back_html, req.css or req.modelCss, req.style_name
    )
    for node in req.subtree or []:
        nf, nb, ncss, nname = await _resolve_style_shells(
            node.style_id, node.front_html, node.back_html, node.css, node.style_name
        )
        node.front_html = nf
        node.back_html = nb
        node.css = ncss
        node.style_name = nname

    try:
        deck = build_anki_deck(
            title=req.title,
            field_names=req.field_names,
            cards=[{"id": c.id, "values": c.values} for c in req.cards],
            css=root_css,
            templates=req.templates,
            deck_uuid=req.normalized_deck_uuid(),
            ancestors=ancestors,
            style_name=root_style_name,
            front_html=root_front_html,
            back_html=root_back_html,
        )
    except ValueError as e:
        if not req.subtree:
            record_deck_operation("export", "error")
            raise HTTPException(status_code=400, detail=str(e))
        deck = build_anki_deck(
            title=req.title,
            field_names=["Front", "Back"],
            cards=[],
            css=root_css,
            templates=req.templates,
            deck_uuid=req.normalized_deck_uuid(),
            ancestors=ancestors,
            style_name=root_style_name,
            front_html=root_front_html,
            back_html=root_back_html,
        )

    package = (
        build_subtree_package(deck, ancestors, req.subtree, user_id=user_id)
        if req.subtree
        else genanki.Package([*build_ancestor_decks(ancestors), deck])
    )
    root_media = collect_style_media_paths(
        css=root_css or "",
        templates=[
            *(t for t in (req.templates or []) if isinstance(t, dict)),
            {"qfmt": root_front_html, "afmt": root_back_html},
        ],
        user_id=user_id,
    )
    if root_media:
        existing = list(getattr(package, "media_files", []) or [])
        for p in root_media:
            if p not in existing:
                existing.append(p)
        package.media_files = existing

    safe_title = "".join(c for c in req.title if c.isalnum() or c in (" ", "_", "-")).strip() or "deck"
    temp_path = os.path.join(tempfile.gettempdir(), f"apkg-{uuid.uuid4().hex}.apkg")
    package.write_to_file(temp_path)

    record_deck_operation("export", "success")

    return FileResponse(
        path=temp_path,
        filename=f"{safe_title}.apkg",
        media_type="application/octet-stream",
        background=BackgroundTask(remove_quietly, temp_path),
    )


@router.post("/api/decks/{deck_id}/apply-ops")
async def apply_deck_ops_endpoint(
    deck_id: str,
    req: DeckApplyOpsRequest,
    user_id: str = Depends(current_user_id),
) -> dict[str, object]:
    result = await database.apply_deck_operations(
        user_id=user_id,
        deck_id=deck_id,
        operations=[op.model_dump() for op in req.operations],
        summary=req.summary,
    )
    if not result:
        record_deck_operation("update", "not_found")
        raise HTTPException(status_code=404, detail="Колоду не знайдено")
    record_deck_operation("update", "success")
    return result


@router.post("/api/decks/{deck_id}/rollback")
async def rollback_deck_endpoint(
    deck_id: str,
    req: RollbackRequest | None = None,
    user_id: str = Depends(current_user_id),
) -> dict[str, object]:
    version_id = req.version_id if req else None
    result = await database.rollback_deck(user_id=user_id, deck_id=deck_id, version_id=version_id)
    if not result:
        raise HTTPException(status_code=404, detail="Попередню версію колоди не знайдено")
    record_deck_operation("update", "success")
    return result
