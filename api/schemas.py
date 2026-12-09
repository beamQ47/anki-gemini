"""Pydantic схем для API."""

from typing import Any

from pydantic import BaseModel


class CardInput(BaseModel):
    """Картка в усталеному вигляді: id для стійкості + values за іменами полів."""
    id: str | None = None
    values: dict[str, str] = {}


class DeckAncestorInput(BaseModel):
    """Один рівень вкладеності для експорту .apkg."""
    id: str | None = None
    title: str = ""


class SubtreeDeckInput(DeckAncestorInput):
    """Нащадок, який теж їде в пакет."""
    deck_id: str | None = None
    field_names: list[str] = []
    css: str = ""
    templates: list[dict[str, Any]] = []
    cards: list[CardInput] = []
    ancestors: list[DeckAncestorInput] = []
    style_name: str | None = None
    style_id: str | None = None
    front_html: str = ""
    back_html: str = ""

    def normalized_uuid(self) -> str | None:
        if not self.deck_id:
            return None
        try:
            from anki_ids import normalize_uuid
            return normalize_uuid(self.deck_id)
        except Exception:
            return None

    def normalized_chain(self) -> list[tuple[str, str]]:
        """Як у DeckExportRequest.normalized_ancestors — без uuid рівень пропускається."""
        from anki_ids import InvalidIdError, normalize_uuid
        out: list[tuple[str, str]] = []
        for item in self.ancestors or []:
            title = (item.title or "").strip()
            if not title or not item.id:
                continue
            try:
                out.append((normalize_uuid(item.id), title))
            except InvalidIdError:
                continue
        return out


class DeckExportRequest(BaseModel):
    title: str = "Моя колода"
    field_names: list[str] = []
    css: str = ""
    templates: list[dict[str, Any]] = []
    cards: list[CardInput] = []
    modelCss: str = ""
    deck_id: str | None = None
    ancestors: list[DeckAncestorInput] = []
    subtree: list[SubtreeDeckInput] = []
    style_name: str | None = None
    style_id: str | None = None
    front_html: str = ""
    back_html: str = ""

    def normalized_deck_uuid(self) -> str | None:
        """Перевіряє deck_id, щоб непрохідний не підмінився тихим fallback."""
        if not self.deck_id:
            return None
        try:
            from anki_ids import normalize_uuid
            return normalize_uuid(self.deck_id)
        except Exception:
            return None

    def normalized_ancestors(self) -> list[tuple[str, str]]:
        """(uuid, назва) для кожного батька, у порядку від кореня."""
        from anki_ids import InvalidIdError, normalize_uuid
        out: list[tuple[str, str]] = []
        for item in self.ancestors or []:
            title = (item.title or "").strip()
            if not title or not item.id:
                continue
            try:
                out.append((normalize_uuid(item.id), title))
            except InvalidIdError:
                continue
        return out


class DeckSaveRequest(BaseModel):
    id: str
    title: str = "Моя колода"
    field_names: list[str] = []
    css: str = ""
    templates: list[dict[str, Any]] = []
    styles: dict[str, Any] = {}
    parent_id: str | None = None
    style_id: str | None = None


class StyleSaveRequest(BaseModel):
    id: str
    name: str = "Стиль"
    css: str = ""
    front_html: str = ""
    back_html: str = ""


class DeckMoveRequest(BaseModel):
    parent_id: str | None = None


class CardsReplaceRequest(BaseModel):
    cards: list[CardInput] = []
    deck_id: str | None = None


class NoteSaveRequest(CardsReplaceRequest):
    """PUT /api/notes/{note_id} — створити або оновити одну картку."""
    pass


class StyleProposalApplyRequest(BaseModel):
    css: str
    name: str | None = None
    summary: str = ""
    deck_id: str | None = None
    qfmt: str | None = None
    afmt: str | None = None
    front_html: str | None = None
    back_html: str | None = None


class RollbackRequest(BaseModel):
    version_id: str | None = None


class DeckOperationInput(BaseModel):
    op: str
    note_id: str | None = None
    fields: dict[str, str] | None = None


class DeckApplyOpsRequest(BaseModel):
    operations: list[DeckOperationInput] = []
    summary: str = ""
