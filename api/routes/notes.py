"""Окремі нотатки (картки)."""

from fastapi import APIRouter, Depends, HTTPException

import db as database
from api.dependencies import current_user_id
from api.schemas import NoteSaveRequest
from observability import record_note_operation

router = APIRouter()


@router.put("/api/notes/{note_id}")
async def edit_note(note_id: str, req: NoteSaveRequest, user_id: str = Depends(current_user_id)) -> database.NoteJson:
    """Створює або оновлює картку за її id."""
    if not req.cards:
        record_note_operation("upsert", "error")
        raise HTTPException(status_code=422, detail="Не передано значення картки")
    values = req.cards[0].values
    note = await database.update_note(user_id, note_id, values)
    if note:
        record_note_operation("update", "success")
        return note
    if not req.deck_id:
        record_note_operation("create", "error")
        raise HTTPException(
            status_code=422,
            detail="Нова картка потребує deck_id — щоб сервер знав, у яку колоду її покласти",
        )
    note = await database.add_note(user_id, req.deck_id, note_id, values)
    if not note:
        record_note_operation("create", "not_found")
        raise HTTPException(status_code=404, detail="Колоду не знайдено")
    record_note_operation("create", "success")
    return note


@router.delete("/api/notes/{note_id}")
async def remove_note(note_id: str, user_id: str = Depends(current_user_id)) -> dict[str, bool]:
    if not await database.delete_note(user_id, note_id):
        record_note_operation("delete", "not_found")
        raise HTTPException(status_code=404, detail="Картку не знайдено")
    record_note_operation("delete", "success")
    return {"deleted": True}
