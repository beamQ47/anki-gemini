"""
Доступ до PostgreSQL (Supabase) через asyncpg.

Правило, без якого тут небезпечно: сервер підключається напряму
роллю postgres, а та Role обходить RLS — політики Supabase на
прямому з'єднанні не діють. Тому кожен запит мусить містити
WHERE user_id = $1 (а для карток — перевірку, що колода належить
користувачеві). Без цього будь-який авторизований користувач читав
би й змінював чужі колоди, просто підставивши чужий id у запит.
"""

import json
import os
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from contextvars import ContextVar
from datetime import datetime
from typing import Any
from urllib.parse import quote

import asyncpg
from fastapi import HTTPException

from anki_ids import deck_anki_id, model_anki_id, model_name_for

_pool: asyncpg.Pool | None = None
_tx_conn: ContextVar[asyncpg.Connection | None] = ContextVar("db_tx_conn", default=None)


def dsn() -> str:
    """Рядок підключення до PostgreSQL.

    Пріоритет у DATABASE_URL. Якщо його немає — збираємо з окремих
    змінних DB_*, щоб вистачало одного DB_PASSWORD, а не всього DSN.
    """
    url = os.getenv("DATABASE_URL", "").strip()
    if not url:
        url = _dsn_from_parts()
    if not url:
        missing = [k for k in ("DB_HOST", "DB_PORT", "DB_NAME", "DB_USER", "DB_PASSWORD")
                   if not os.getenv(k, "").strip()]
        raise HTTPException(
            status_code=503,
            detail="Немає налаштувань БД. Додай у .env DATABASE_URL або DB_PASSWORD. "
                   "Бракує: " + (", ".join(missing) if missing else "нічого"),
        )
    # asyncpg не приймає стару схему postgres:// — потрібна postgresql://
    if url.startswith("postgres://"):
        url = "postgresql://" + url[len("postgres://"):]
    return url


def is_db_configured() -> bool:
    """Повертає True, якщо налаштовано DATABASE_URL або всі частини DB_*."""
    if os.getenv("DATABASE_URL", "").strip():
        return True
    return bool(_dsn_from_parts())


def _dsn_from_parts() -> str:
    """Складає DSN із DB_HOST / DB_PORT / DB_NAME / DB_USER / DB_PASSWORD."""
    host = os.getenv("DB_HOST", "").strip()
    port = os.getenv("DB_PORT", "").strip()
    name = os.getenv("DB_NAME", "").strip()
    user = os.getenv("DB_USER", "").strip()
    password = os.getenv("DB_PASSWORD", "")
    if not all((host, port, name, user, password)):
        return ""
    return (f"postgresql://{quote(user, safe='')}:{quote(password, safe='')}"
            f"@{host}:{port}/{name}")


async def get_pool() -> asyncpg.Pool:
    global _pool
    if _pool is not None:
        pool_loop = getattr(_pool, "_loop", None)
        if getattr(_pool, "_closed", False) or (pool_loop is not None and pool_loop.is_closed()):
            _pool = None
    if _pool is None:
        _pool = await asyncpg.create_pool(
            dsn(),
            # Обов'язково для transaction pooler (:6543) — інакше
            # asyncpg готує запити заради і кешує їх, а пулер щоразу
            # віддає інший бекенд, і підготовлений запит більше не
            # дійшов би до сервера.
            statement_cache_size=0,
            min_size=1,
            max_size=5,
        )
    return _pool


async def close_pool() -> None:
    global _pool
    if _pool is not None:
        pool = _pool
        _pool = None
        try:
            pool_loop = getattr(pool, "_loop", None)
            if pool_loop is None or not pool_loop.is_closed():
                await pool.close()
        except RuntimeError:
            pass


async def _get_executor() -> asyncpg.Connection | asyncpg.Pool:
    """Повертає активне транзакційне з'єднання або пул."""
    con = _tx_conn.get()
    if con is not None:
        return con
    return await get_pool()


@asynccontextmanager
async def transaction() -> AsyncIterator[None]:
    """Виконує вкладені виклики db.* у межах єдиної PostgreSQL-транзакції."""
    if _tx_conn.get() is not None or not is_db_configured():
        yield
        return
    pool = await get_pool()
    async with pool.acquire() as con, con.transaction():
        token = _tx_conn.set(con)
        try:
            yield
        finally:
            _tx_conn.reset(token)


# --- ПЕРЕТВОРЕННЯ РЯДКІВ У ФОРМАТ ФРОНТЕНДУ ---

DeckJson = dict[str, Any]
StyleJson = dict[str, Any]
NoteJson = dict[str, Any]


def deck_to_json(row: asyncpg.Record) -> DeckJson:
    """Колода в тому ж вигляді, який очікує decks.js."""
    return {
        "id": str(row["id"]),
        "parentId": str(row["parent_id"]) if row["parent_id"] else None,
        "styleId": str(row["style_id"]) if row["style_id"] else None,
        "title": row["title"],
        "fieldNames": json.loads(row["field_names"]) if isinstance(row["field_names"], str) else (row["field_names"] or []),
        "css": row["css"] or "",
        "templates": json.loads(row["templates"]) if isinstance(row["templates"], str) else (row["templates"] or []),
        "styles": json.loads(row["styles"]) if isinstance(row["styles"], str) else (row["styles"] or EMPTY_STYLES),
        "state": row["state"],
        "updatedAt": int(row["updated_at"].timestamp() * 1000),
        "createdAt": int(row["created_at"].timestamp() * 1000),
    }


def style_to_json(row: asyncpg.Record) -> StyleJson:
    keys = set(row.keys())
    return {
        "id": str(row["id"]),
        "name": row["name"],
        "css": row["css"] or "",
        "frontHtml": (row["front_html"] or "") if "front_html" in keys else "",
        "backHtml": (row["back_html"] or "") if "back_html" in keys else "",
        "createdAt": int(row["created_at"].timestamp() * 1000),
        "updatedAt": int(row["updated_at"].timestamp() * 1000),
    }


def note_to_json(row: asyncpg.Record) -> NoteJson:
    return {
        "id": str(row["id"]),
        "values": json.loads(row["field_values"]) if isinstance(row["field_values"], str) else (row["field_values"] or {}),
        "createdAt": int(row["created_at"].timestamp() * 1000),
    }


DECK_COLUMNS = "id, parent_id, style_id, title, state, field_names, css, templates, styles, created_at, updated_at"
STYLE_COLUMNS = "id, name, css, front_html, back_html, created_at, updated_at"

# Бібліотека стилів — об'єкт, бо активний стиль живе в ньому сам
# (styles.activeId). Окремою колонкою він був би другим джерелом
# істини: можна було б зберегти активний стиль, якого в бібліотеці немає.
EMPTY_STYLES: dict[str, Any] = {"activeId": "", "items": []}


def styles_json(styles: Any) -> str:
    """Бібліотека стилів для jsonb: завжди об'єкт, ніколи null."""
    if not isinstance(styles, dict):
        return json.dumps(EMPTY_STYLES, ensure_ascii=False)
    items = styles.get("items")
    active = styles.get("activeId")
    payload = {
        "activeId": active if isinstance(active, str) else "",
        "items": items if isinstance(items, list) else [],
    }
    return json.dumps(payload, ensure_ascii=False)


# --- БІБЛІОТЕКА СТИЛІВ АКАУНТУ ---
#
# Стиль належить користувачу, а не колоді. Колода посилається на нього
# через style_id і зберігає css-знімок: експорт .apkg не повинен залежати
# від того, чи рядок бібліотеки ще існує.

async def _resolve_style(user_id: str, style_id: str | None) -> str | None:
    """Перевіряє, що стиль існує і належить користувачу. Інакше None.

    Чужий style_id не можна записати в колоду навіть випадково: інакше
    колода посилалася б на стиль, якого користувач не бачить у списку.
    """
    if not style_id:
        return None
    try:
        style_uuid = _uuid(style_id, "style")
    except HTTPException:
        return None
    pool = await get_pool()
    owned = await pool.fetchval(
        "select 1 from styles where id = $1 and user_id = $2", style_uuid, user_id
    )
    return str(style_uuid) if owned else None


async def list_styles(user_id: str) -> list[StyleJson]:
    pool = await get_pool()
    rows = await pool.fetch(
        f"select {STYLE_COLUMNS} from styles where user_id = $1 "
        "order by updated_at desc, lower(name)",
        user_id,
    )
    return [style_to_json(row) for row in rows]


async def get_style(user_id: str, style_id: str) -> StyleJson | None:
    pool = await get_pool()
    row = await pool.fetchrow(
        f"select {STYLE_COLUMNS} from styles where id = $1 and user_id = $2",
        _uuid(style_id, "style"), user_id,
    )
    return style_to_json(row) if row else None


async def create_style(
    user_id: str,
    style_id: str,
    name: str,
    css: str,
    front_html: str = "",
    back_html: str = "",
) -> StyleJson | None:
    """Створює або оновлює стиль. on conflict (id) — як у create_deck.

    Форма POST використовується і для створення, і для повторного
    збереження: фронтенд не мусить пам'ятати, чи рядок уже на сервері.
    """
    pool = await get_pool()
    try:
        row = await pool.fetchrow(
            f"""
            insert into styles (id, user_id, name, css, front_html, back_html)
            values ($1, $2, $3, $4, $5, $6)
            on conflict (id) do update
                set name = excluded.name,
                    css = excluded.css,
                    front_html = excluded.front_html,
                    back_html = excluded.back_html,
                    updated_at = now()
            where styles.user_id = $2
            returning {STYLE_COLUMNS}
            """,
            _uuid(style_id, "style"), user_id, name.strip(), css or "", front_html or "", back_html or "",
        )
    except asyncpg.UniqueViolationError:
        raise HTTPException(
            status_code=409,
            detail=f"Стиль із назвою «{name.strip()}» вже є",
        )
    return style_to_json(row) if row else None


async def update_style(
    user_id: str,
    style_id: str,
    name: str,
    css: str,
    front_html: str | None = None,
    back_html: str | None = None,
) -> StyleJson | None:
    """Оновлює стиль і CSS усіх колод, які на нього посилаються.

    Інакше колода лишилася б зі старим знімком: у списку був би новий
    CSS, а в .apkg — старий. Робимо в одній транзакції, щоб не було стану
    «стиль оновлено, колоди — ні».
    """
    pool = await get_pool()
    style_uuid = _uuid(style_id, "style")
    async with pool.acquire() as conn:
        async with conn.transaction():
            try:
                row = await conn.fetchrow(
                    f"""
                    update styles
                       set name = $3,
                           css = $4,
                           front_html = coalesce($5, front_html),
                           back_html = coalesce($6, back_html),
                           updated_at = now()
                     where id = $1 and user_id = $2
                    returning {STYLE_COLUMNS}
                    """,
                    style_uuid, user_id, name.strip(), css or "", front_html, back_html,
                )
            except asyncpg.UniqueViolationError:
                raise HTTPException(
                    status_code=409,
                    detail=f"Стиль із назвою «{name.strip()}» вже є",
                )
            if not row:
                return None
            await conn.execute(
                """
                update decks
                   set css = $3, updated_at = now()
                 where style_id = $1 and user_id = $2
                """,
                style_uuid, user_id, css or "",
            )
    return style_to_json(row)


async def delete_style(user_id: str, style_id: str) -> bool:
    """Видаляє стиль. Колоди лишаються зі своїм css-знімком.

    ON DELETE SET NULL очистить style_id, тож колода більше не показує
    видалений стиль, але .apkg усе ще має її CSS.
    """
    pool = await get_pool()
    status = await pool.execute(
        "delete from styles where id = $1 and user_id = $2",
        _uuid(style_id, "style"), user_id,
    )
    return status.endswith("1") if isinstance(status, str) else False


# --- ІЄРАРХІЯ КОЛОД ---
#
# parent_id — єдине джерело істини про вкладеність. Назва з "::" у ній
# не зберігається: вона лише вигляд для Anki і для інтерфейсу, а
# розгадувати її знову на сервері — значить допускати розбіжність між
# тим, що бачить користувач, і тим, що лежить у базі.

async def _resolve_parent(user_id: str, parent_id: str | None, deck_id: str | None = None) -> str | None:
    """Перевіряє батька і повертає його uuid або None.

    Чужий або неіснуючий батьк — це не помилка запиту, а відсутність
    батька: колода опиняється в корені. Так користувач не втрачає
    колоду через одну неправильну посилання в localStorage.

    Для створення це єдино правильна поведінка: батька ще нема, тож
    втрачати нічого. Для перенесення — ні: там мовчки кинути колоду в
    корінь означало б непомітно зруйнувати наявне дерево, тому
    move_deck використовує _parent_for_move, яка відмовляє голосно.
    """
    if not parent_id:
        return None
    try:
        parent_uuid = _uuid(parent_id, "deck")
    except HTTPException:
        return None
    if deck_id and str(parent_uuid) == str(deck_id):
        return None

    pool = await get_pool()
    owned = await pool.fetchval(
        "select 1 from decks where id = $1 and user_id = $2", parent_uuid, user_id
    )
    if not owned:
        return None
    if deck_id and await _is_descendant(pool, user_id, str(parent_uuid), str(deck_id)):
        return None
    return str(parent_uuid)


async def _parent_for_move(user_id: str, deck_id: str, parent_id: str | None) -> str | None:
    """Те саме, але для перенесення: поганий батьк — це помилка, а не корінь.

    Різниця з _resolve_parent не косметична. «Перенести під іншу гілку»
    означає «зміни наявного батька»; якщо замість цього колода тихо
    опиниться в корені, користувач втратить зв'язок, який бачив на
    екрані, і не дізнається про це — аж поки не спробує експортувати
    лекцію й не знайде її не в тому дереві.
    """
    if not parent_id:
        return None
    parent_uuid = _uuid(parent_id, "deck")  # кривий id -> 422
    if str(parent_uuid) == str(deck_id):
        raise HTTPException(status_code=409, detail="Колоду не можна вкласти в саму себе")

    pool = await get_pool()
    owned = await pool.fetchval(
        "select 1 from decks where id = $1 and user_id = $2", parent_uuid, user_id
    )
    if not owned:
        # 404, а не 403: колода чужа і колоди не існує — неоднозначно
        # повідомляти, що вона десь є.
        raise HTTPException(status_code=404, detail="Батьківської колоди не знайдено")
    if await _is_descendant(pool, user_id, str(parent_uuid), str(deck_id)):
        raise HTTPException(
            status_code=409, detail="Не можна перенести колоду в її власну підколоду"
        )
    return str(parent_uuid)


async def _is_descendant(pool: asyncpg.Pool, user_id: str, candidate_id: str, ancestor_id: str) -> bool:
    """Чи є candidate_id нащадком ancestor_id (замикання вниз по parent_id).

    Рекурсивний CTE, бо глибину заздалегідь не знаємо, а обмежень на
    неї в схемі немає. Без цієї перевірки A можна було б підвісити під B,
    а B під A, і дерево втратило б обидві колоди назавжди.
    """
    return bool(await pool.fetchval(
        """
        with recursive subtree as (
            select id from decks where id = $2 and user_id = $1
            union all
            select d.id from decks d
            join subtree s on d.parent_id = s.id
            where d.user_id = $1
        )
        select 1 from subtree where id = $3 limit 1
        """,
        user_id, _uuid(ancestor_id, "deck"), _uuid(candidate_id, "deck"),
    ))


async def count_descendants(user_id: str, deck_id: str) -> int:
    """Скільки колод зникне разом із цією (ON DELETE CASCADE)."""
    pool = await get_pool()
    return int(await pool.fetchval(
        """
        with recursive subtree as (
            select id from decks where id = $2 and user_id = $1
            union all
            select d.id from decks d
            join subtree s on d.parent_id = s.id
            where d.user_id = $1
        )
        select count(*) from subtree
        """,
        user_id, _uuid(deck_id, "deck"),
    ) or 0) - 1


# --- КОЛОДИ ---

async def list_decks(user_id: str) -> list[DeckJson]:
    pool = await get_pool()
    decks = await pool.fetch(
        f"select {DECK_COLUMNS} from decks where user_id = $1 order by updated_at desc",
        user_id,
    )
    if not decks:
        return []

    notes = await pool.fetch(
        """
        select n.id, n.deck_id, n.field_values, n.created_at
        from notes n
        join decks d on d.id = n.deck_id
        where d.user_id = $1
        order by n.created_at
        """,
        user_id,
    )

    by_deck: dict[str, list[asyncpg.Record]] = {}
    for note in notes:
        by_deck.setdefault(str(note["deck_id"]), []).append(note)

    result = []
    for deck in decks:
        payload = deck_to_json(deck)
        payload["cards"] = [note_to_json(n) for n in by_deck.get(payload["id"], [])]
        result.append(payload)
    return result


async def get_deck(user_id: str, deck_id: str) -> DeckJson | None:
    pool = await get_pool()
    deck = await pool.fetchrow(
        f"select {DECK_COLUMNS} from decks where id = $1 and user_id = $2",
        _uuid(deck_id, "deck"),
        user_id,
    )
    if not deck:
        return None
    notes = await pool.fetch(
        "select id, field_values, created_at from notes where deck_id = $1 order by created_at",
        deck["id"],
    )
    payload = deck_to_json(deck)
    payload["cards"] = [note_to_json(n) for n in notes]
    return payload


async def create_deck(
    user_id: str,
    deck_id: str,
    title: str,
    field_names: list[str],
    css: str,
    templates: list[Any],
    parent_id: str | None = None,
    styles: Any = None,
    style_id: str | None = None,
) -> DeckJson:
    parent_uuid = await _resolve_parent(user_id, parent_id, deck_id)
    style_uuid = await _resolve_style(user_id, style_id)
    pool = await get_pool()
    try:
        row = await pool.fetchrow(
            f"""
            insert into decks (id, user_id, parent_id, style_id, title, state, field_names, css, templates,
                               styles, anki_deck_id, anki_model_id, model_name)
            values ($1, $2, $3, $4, $5, 'draft', $6::jsonb, $7, $8::jsonb, $9::jsonb, $10, $11, $12)
            on conflict (id) do update
                set title = excluded.title,
                    parent_id = excluded.parent_id,
                    style_id = excluded.style_id,
                    field_names = excluded.field_names,
                    css = excluded.css,
                    templates = excluded.templates,
                    styles = excluded.styles,
                    anki_deck_id = excluded.anki_deck_id,
                    anki_model_id = excluded.anki_model_id,
                    model_name = excluded.model_name,
                    updated_at = now()
            where decks.user_id = $2
            returning {DECK_COLUMNS}
            """,
            _uuid(deck_id, "deck"), user_id, parent_uuid, style_uuid, title,
            json.dumps(field_names, ensure_ascii=False), css or "",
            json.dumps(templates or [], ensure_ascii=False), styles_json(styles),
            deck_anki_id(deck_id), model_anki_id(deck_id), model_name_for(deck_id),
        )
    except asyncpg.UniqueViolationError:
        # decks_sibling_title_idx: два однакові назви в одній батьківській
        # колоді. 409, а не 500 — клієнт має зрозуміти, що треба змінити назву.
        raise HTTPException(
            status_code=409,
            detail=f"У цій колоді вже є підколода «{title}»",
        )
    if not row:
        raise HTTPException(status_code=403, detail="Не вдалося створити колоду")
    payload = deck_to_json(row)
    payload["cards"] = []
    return payload


UNSET = object()


async def update_deck(
    user_id: str,
    deck_id: str,
    title: str,
    field_names: list[str],
    css: str,
    templates: list[Any],
    parent_id: str | None = None,
    styles: Any = None,
    style_id: Any = UNSET,
) -> DeckJson | None:
    # parent_id=None означає «не змінювати вкладеність», а не «перенести в
    # корінь»: PUT редагує вміст колоди, і раптове відчеплення від батька
    # було б несподіваним. Явний перенос — окремий запит move_deck.
    #
    # style_id=_UNSET — «не чіпати стиль». Явний null очищає посилання:
    # інакше не було б способу відв'язати стиль від колоди. Клієнт, який
    # поле не надіслав, не мусить втратити вже вибраний стиль.
    parent_uuid = await _resolve_parent(user_id, parent_id, deck_id)
    pool = await get_pool()

    sets = [
        "title = $3",
        "field_names = $4::jsonb",
        "css = $5",
        "templates = $6::jsonb",
        "styles = $7::jsonb",
    ]

    args: list[str | None] = [
        _uuid(deck_id, "deck"), user_id, title,
        json.dumps(field_names, ensure_ascii=False), css or "",
        json.dumps(templates or [], ensure_ascii=False), styles_json(styles),
    ]
    if style_id is not UNSET:
        args.append(await _resolve_style(user_id, style_id))
        sets.append(f"style_id = ${len(args)}")
    if not (parent_uuid is None and parent_id in (None, "")):
        args.append(parent_uuid)
        sets.append(f"parent_id = ${len(args)}")
    sets.append("updated_at = now()")

    try:
        row = await pool.fetchrow(
            f"update decks set {', '.join(sets)} "
            f"where id = $1 and user_id = $2 returning {DECK_COLUMNS}",
            *args,
        )
    except asyncpg.UniqueViolationError:
        raise HTTPException(
            status_code=409,
            detail=f"У цій колоді вже є підколода «{title}»",
        )
    return deck_to_json(row) if row else None


async def move_deck(user_id: str, deck_id: str, parent_id: str | None) -> DeckJson | None:
    """Переносить колоду в іншу гілку, зберігаючи вміст.

    Окремий запит, а не правець update_deck: перенесення змінює структуру
    для всіх нащадків, тому воно мусить бути помітним кроком, а не
    побічним ефектом редагування колоди.
    """
    deck_uuid = _uuid(deck_id, "deck")
    pool = await get_pool()

    owned = await pool.fetchval(
        "select 1 from decks where id = $1 and user_id = $2", deck_uuid, user_id
    )
    if not owned:
        return None

    parent_uuid = await _parent_for_move(user_id, str(deck_uuid), parent_id)

    try:
        row = await pool.fetchrow(
            f"update decks set parent_id = $3, updated_at = now() "
            f"where id = $1 and user_id = $2 returning {DECK_COLUMNS}",
            deck_uuid, user_id, parent_uuid,
        )
    except asyncpg.UniqueViolationError:
        raise HTTPException(status_code=409, detail="У цієї колоди вже є така підколода")
    return deck_to_json(row) if row else None


async def delete_deck(user_id: str, deck_id: str) -> bool:
    pool = await get_pool()
    status = await pool.execute(
        "delete from decks where id = $1 and user_id = $2",
        _uuid(deck_id, "deck"), user_id,
    )
    return status.endswith("1") if isinstance(status, str) else False


# --- КАРТКИ ---

async def add_note(user_id: str, deck_id: str, note_id: str, values: dict[str, Any]) -> NoteJson | None:
    pool = await get_pool()
    deck_uuid = _uuid(deck_id, "deck")
    row = await pool.fetchrow(
        """
        insert into notes (id, deck_id, guid, field_values, position)
        select $3::uuid, d.id, $3::text, $4::jsonb,
               coalesce((select count(*) from notes n2 where n2.deck_id = d.id), 0)
        from decks d
        where d.id = $1 and d.user_id = $2
        on conflict (id) do update
            set field_values = excluded.field_values, updated_at = now()
            where notes.deck_id = excluded.deck_id
        returning id, field_values, created_at
        """,
        deck_uuid, user_id, _uuid(note_id, "card"),
        json.dumps(values or {}, ensure_ascii=False),
    )
    return note_to_json(row) if row else None


async def update_note(user_id: str, note_id: str, values: dict[str, Any]) -> NoteJson | None:
    pool = await get_pool()
    row = await pool.fetchrow(
        """
        update notes n
        set field_values = $3::jsonb, updated_at = now()
        from decks d
        where n.id = $1 and n.deck_id = d.id and d.user_id = $2
        returning n.id, n.field_values, n.created_at
        """,
        _uuid(note_id, "card"), user_id,
        json.dumps(values or {}, ensure_ascii=False),
    )
    return note_to_json(row) if row else None


async def delete_note(user_id: str, note_id: str) -> bool:
    pool = await get_pool()
    status = await pool.execute(
        """
        delete from notes n using decks d
        where n.id = $1 and n.deck_id = d.id and d.user_id = $2
        """,
        _uuid(note_id, "card"), user_id,
    )
    return status.endswith("1") if isinstance(status, str) else False


async def replace_notes(user_id: str, deck_id: str, cards: list[dict[str, Any]]) -> dict[str, list[NoteJson]] | None:
    """Повна заміна карток колоди однією транзакцією.

    Сценарій повторного .apkg-імпорту: Anki очікує, що колода буде
    саме такою. Якщо видалення і вставка йшли б окремими запитами,
    збій посередині лишив би колоду без карток — а користувач побачив
    б порожню колоду замість своїх даних.
    """
    pool = await get_pool()
    deck_uuid = _uuid(deck_id, "deck")
    async with pool.acquire() as conn:
        async with conn.transaction():
            owned = await conn.fetchval(
                "select 1 from decks where id = $1 and user_id = $2", deck_uuid, user_id
            )
            if not owned:
                return None

            await conn.execute("delete from notes where deck_id = $1", deck_uuid)
            records = [
                (
                    _uuid(card["id"], "card"),
                    deck_uuid,
                    str(_uuid(card["id"], "card")),
                    json.dumps(card.get("values") or {}, ensure_ascii=False),
                    position,
                )
                for position, card in enumerate(cards or [])
            ]
            if records:
                await conn.executemany(
                    """
                    insert into notes (id, deck_id, guid, field_values, position)
                    values ($1, $2, $3, $4::jsonb, $5)
                    on conflict (id) do update
                        set field_values = excluded.field_values,
                            position = excluded.position,
                            updated_at = now()
                        where notes.deck_id = excluded.deck_id
                    """,
                    records,
                )

    notes = await pool.fetch(
        "select id, field_values, created_at from notes where deck_id = $1 order by position, created_at",
        deck_uuid,
    )
    return {"cards": [note_to_json(n) for n in notes]}


async def delete_notes_of_deck(user_id: str, deck_id: str) -> int:
    """Видаляє всі картки колоди, не торкаючись самої колоди.

    Повертає кількість видалених рядків. Колода, її поля, CSS і шаблони
    лишаються на місці — саме це й потрібно для «очистити колоду».
    """
    pool = await get_pool()
    status = await pool.execute(
        """
        delete from notes n using decks d
        where n.deck_id = d.id and d.id = $1 and d.user_id = $2
        """,
        _uuid(deck_id, "deck"), user_id,
    )
    try:
        return int(status.split()[-1]) if isinstance(status, str) else 0
    except ValueError:
        return 0


MAX_VERSIONS_PER_OBJECT = 10
_versions_tables_ready = False


async def _ensure_version_tables(conn_or_pool: Any) -> None:
    global _versions_tables_ready
    if _versions_tables_ready:
        return
    await conn_or_pool.execute(
        """
        CREATE TABLE IF NOT EXISTS public.style_versions (
            id         uuid        PRIMARY KEY DEFAULT gen_random_uuid(),
            seq        bigserial   NOT NULL,
            style_id   uuid        NOT NULL REFERENCES public.styles(id) ON DELETE CASCADE,
            user_id    uuid        NOT NULL,
            name       text        NOT NULL DEFAULT '',
            css        text        NOT NULL DEFAULT '',
            front_html text        NOT NULL DEFAULT '',
            back_html  text        NOT NULL DEFAULT '',
            summary    text        NOT NULL DEFAULT '',
            created_at timestamptz NOT NULL DEFAULT now()
        );
        ALTER TABLE public.style_versions ADD COLUMN IF NOT EXISTS seq bigserial;
        ALTER TABLE public.style_versions ADD COLUMN IF NOT EXISTS front_html text NOT NULL DEFAULT '';
        ALTER TABLE public.style_versions ADD COLUMN IF NOT EXISTS back_html text NOT NULL DEFAULT '';
        CREATE INDEX IF NOT EXISTS style_versions_style_seq_idx
            ON public.style_versions (style_id, seq DESC);

        CREATE TABLE IF NOT EXISTS public.deck_versions (
            id          uuid        PRIMARY KEY DEFAULT gen_random_uuid(),
            seq         bigserial   NOT NULL,
            deck_id     uuid        NOT NULL REFERENCES public.decks(id) ON DELETE CASCADE,
            user_id     uuid        NOT NULL,
            title       text        NOT NULL DEFAULT '',
            field_names jsonb       NOT NULL DEFAULT '[]'::jsonb,
            css         text        NOT NULL DEFAULT '',
            templates   jsonb       NOT NULL DEFAULT '[]'::jsonb,
            snapshot    jsonb       NOT NULL DEFAULT '[]'::jsonb,
            summary     text        NOT NULL DEFAULT '',
            created_at  timestamptz NOT NULL DEFAULT now()
        );
        ALTER TABLE public.deck_versions ADD COLUMN IF NOT EXISTS seq bigserial;
        CREATE INDEX IF NOT EXISTS deck_versions_deck_seq_idx
            ON public.deck_versions (deck_id, seq DESC);
        """
    )
    _versions_tables_ready = True


async def apply_style_proposal(
    user_id: str,
    style_id: str,
    new_css: str,
    new_name: str | None = None,
    summary: str = "",
    deck_id: str | None = None,
    qfmt: str | None = None,
    afmt: str | None = None,
    front_html: str | None = None,
    back_html: str | None = None,
) -> dict[str, Any] | None:
    """Зберігає поточну версію стилю в style_versions (макс 10) та застосовує нову."""
    pool = await get_pool()
    await _ensure_version_tables(pool)
    style_uuid = _uuid(style_id, "style")

    async with pool.acquire() as conn:
        async with conn.transaction():
            current = await conn.fetchrow(
                f"select {STYLE_COLUMNS} from styles where id = $1 and user_id = $2",
                style_uuid,
                user_id,
            )
            if not current:
                return None

            ver_row = await conn.fetchrow(
                """
                insert into style_versions (style_id, user_id, name, css, front_html, back_html, summary)
                values ($1, $2, $3, $4, $5, $6, $7)
                returning id
                """,
                style_uuid,
                user_id,
                current["name"],
                current["css"] or "",
                current["front_html"] or "",
                current["back_html"] or "",
                summary or "",
            )

            await conn.execute(
                """
                delete from style_versions
                 where style_id = $1
                   and id not in (
                     select id from style_versions
                      where style_id = $1
                      order by seq desc
                      limit $2
                   )
                """,
                style_uuid,
                MAX_VERSIONS_PER_OBJECT,
            )

            final_name = (new_name or current["name"]).strip()
            final_front = front_html if front_html is not None else (current["front_html"] or "")
            final_back = back_html if back_html is not None else (current["back_html"] or "")
            updated_row = await conn.fetchrow(
                f"""
                update styles
                   set name = $3, css = $4, front_html = $5, back_html = $6, updated_at = now()
                 where id = $1 and user_id = $2
                returning {STYLE_COLUMNS}
                """,
                style_uuid,
                user_id,
                final_name,
                new_css or "",
                final_front,
                final_back,
            )

            await conn.execute(
                """
                update decks
                   set css = $3, updated_at = now()
                 where style_id = $1 and user_id = $2
                """,
                style_uuid,
                user_id,
                new_css or "",
            )

            if deck_id and (qfmt is not None or afmt is not None):
                deck_uuid = _uuid(deck_id, "deck")
                deck_row = await conn.fetchrow(
                    "select templates from decks where id = $1 and user_id = $2",
                    deck_uuid,
                    user_id,
                )
                if deck_row:
                    raw_tpls = deck_row["templates"]
                    tpls = json.loads(raw_tpls) if isinstance(raw_tpls, str) else list(raw_tpls or [])
                    first = dict(tpls[0]) if tpls else {"name": "Картка 1"}
                    if qfmt is not None:
                        first["qfmt"] = qfmt
                    if afmt is not None:
                        first["afmt"] = afmt
                    new_tpls = [first, *tpls[1:]] if tpls else [first]
                    await conn.execute(
                        "update decks set templates = $3::jsonb, updated_at = now() where id = $1 and user_id = $2",
                        deck_uuid,
                        user_id,
                        json.dumps(new_tpls, ensure_ascii=False),
                    )

            history_count = int(
                await conn.fetchval(
                    "select count(*) from style_versions where style_id = $1 and user_id = $2",
                    style_uuid,
                    user_id,
                )
                or 0
            )

    return {
        "style": style_to_json(updated_row),
        "version_id": str(ver_row["id"]),
        "history_count": history_count,
    }


async def rollback_style(
    user_id: str,
    style_id: str,
    version_id: str | None = None,
) -> dict[str, Any] | None:
    """Відновлює попередню (або вказану) версію стилю з style_versions."""
    pool = await get_pool()
    await _ensure_version_tables(pool)
    style_uuid = _uuid(style_id, "style")

    async with pool.acquire() as conn:
        async with conn.transaction():
            if version_id:
                ver_uuid = _uuid(version_id, "version")
                ver = await conn.fetchrow(
                    """
                    select id, seq, name, css, front_html, back_html from style_versions
                     where id = $1 and style_id = $2 and user_id = $3
                    """,
                    ver_uuid,
                    style_uuid,
                    user_id,
                )
            else:
                ver = await conn.fetchrow(
                    """
                    select id, seq, name, css, front_html, back_html from style_versions
                     where style_id = $1 and user_id = $2
                     order by seq desc
                     limit 1
                    """,
                    style_uuid,
                    user_id,
                )
            if not ver:
                return None

            restored_row = await conn.fetchrow(
                f"""
                update styles
                   set name = $3,
                       css = $4,
                       front_html = $5,
                       back_html = $6,
                       updated_at = now()
                 where id = $1 and user_id = $2
                returning {STYLE_COLUMNS}
                """,
                style_uuid,
                user_id,
                ver["name"],
                ver["css"] or "",
                ver["front_html"] or "",
                ver["back_html"] or "",
            )
            if not restored_row:
                return None

            await conn.execute(
                """
                update decks
                   set css = $3, updated_at = now()
                 where style_id = $1 and user_id = $2
                """,
                style_uuid,
                user_id,
                ver["css"] or "",
            )
            await conn.execute(
                "delete from style_versions where style_id = $1 and user_id = $2 and seq >= $3",
                style_uuid,
                user_id,
                ver["seq"],
            )

            remaining = int(
                await conn.fetchval(
                    "select count(*) from style_versions where style_id = $1 and user_id = $2",
                    style_uuid,
                    user_id,
                )
                or 0
            )

    return {
        "style": style_to_json(restored_row),
        "restored_version_id": str(ver["id"]),
        "history_count": remaining,
    }


async def apply_deck_operations(
    user_id: str,
    deck_id: str,
    operations: list[dict[str, Any]],
    summary: str = "",
) -> dict[str, Any] | None:
    """Зберігає знімок колоди в deck_versions (макс 10) та застосовує операції по note_id."""
    import uuid as _uuid_mod

    pool = await get_pool()
    await _ensure_version_tables(pool)
    deck_uuid = _uuid(deck_id, "deck")

    async with pool.acquire() as conn:
        async with conn.transaction():
            deck_row = await conn.fetchrow(
                f"select {DECK_COLUMNS} from decks where id = $1 and user_id = $2",
                deck_uuid,
                user_id,
            )
            if not deck_row:
                return None

            existing_notes = await conn.fetch(
                "select id, field_values, position from notes where deck_id = $1 order by position, created_at",
                deck_uuid,
            )
            snapshot = [
                {
                    "id": str(n["id"]),
                    "values": json.loads(n["field_values"]) if isinstance(n["field_values"], str) else (n["field_values"] or {}),
                }
                for n in existing_notes
            ]

            ver_row = await conn.fetchrow(
                """
                insert into deck_versions (deck_id, user_id, title, field_names, css, templates, snapshot, summary)
                values ($1, $2, $3, $4::jsonb, $5, $6::jsonb, $7::jsonb, $8)
                returning id
                """,
                deck_uuid,
                user_id,
                deck_row["title"],
                json.dumps(json.loads(deck_row["field_names"]) if isinstance(deck_row["field_names"], str) else (deck_row["field_names"] or []), ensure_ascii=False),
                deck_row["css"] or "",
                json.dumps(json.loads(deck_row["templates"]) if isinstance(deck_row["templates"], str) else (deck_row["templates"] or []), ensure_ascii=False),
                json.dumps(snapshot, ensure_ascii=False),
                summary or "",
            )

            await conn.execute(
                """
                delete from deck_versions
                 where deck_id = $1
                   and id not in (
                     select id from deck_versions
                      where deck_id = $1
                      order by seq desc
                      limit $2
                   )
                """,
                deck_uuid,
                MAX_VERSIONS_PER_OBJECT,
            )

            next_pos = max((int(n["position"] or 0) for n in existing_notes), default=-1) + 1
            applied = {"updated": 0, "added": 0, "deleted": 0}

            for op_item in operations or []:
                op = str(op_item.get("op") or "").lower()
                if op == "update" and op_item.get("note_id") and isinstance(op_item.get("fields"), dict):
                    note_uuid = _uuid(op_item["note_id"], "note")
                    status = await conn.execute(
                        """
                        update notes
                           set field_values = $3::jsonb, updated_at = now()
                         where id = $1 and deck_id = $2
                        """,
                        note_uuid,
                        deck_uuid,
                        json.dumps(op_item["fields"], ensure_ascii=False),
                    )
                    if isinstance(status, str) and status.endswith("1"):
                        applied["updated"] += 1
                elif op == "delete" and op_item.get("note_id"):
                    note_uuid = _uuid(op_item["note_id"], "note")
                    status = await conn.execute(
                        "delete from notes where id = $1 and deck_id = $2",
                        note_uuid,
                        deck_uuid,
                    )
                    if isinstance(status, str) and status.endswith("1"):
                        applied["deleted"] += 1
                elif op == "add" and isinstance(op_item.get("fields"), dict):
                    new_id = str(_uuid_mod.uuid4())
                    await conn.execute(
                        """
                        insert into notes (id, deck_id, guid, field_values, position)
                        values ($1, $2, $3, $4::jsonb, $5)
                        """,
                        new_id,
                        deck_uuid,
                        new_id,
                        json.dumps(op_item["fields"], ensure_ascii=False),
                        next_pos,
                    )
                    next_pos += 1
                    applied["added"] += 1

            await conn.execute("update decks set updated_at = now() where id = $1", deck_uuid)
            history_count = int(
                await conn.fetchval(
                    "select count(*) from deck_versions where deck_id = $1 and user_id = $2",
                    deck_uuid,
                    user_id,
                )
                or 0
            )

    updated_deck = await get_deck(user_id, deck_id)
    return {
        "deck": updated_deck,
        "version_id": str(ver_row["id"]),
        "history_count": history_count,
        "applied": applied,
    }


async def rollback_deck(
    user_id: str,
    deck_id: str,
    version_id: str | None = None,
) -> dict[str, Any] | None:
    """Відновлює попередній знімок колоди і її нотаток із deck_versions."""
    pool = await get_pool()
    await _ensure_version_tables(pool)
    deck_uuid = _uuid(deck_id, "deck")

    async with pool.acquire() as conn:
        async with conn.transaction():
            if version_id:
                ver_uuid = _uuid(version_id, "version")
                ver = await conn.fetchrow(
                    """
                    select id, seq, title, field_names, css, templates, snapshot
                      from deck_versions
                     where id = $1 and deck_id = $2 and user_id = $3
                    """,
                    ver_uuid,
                    deck_uuid,
                    user_id,
                )
            else:
                ver = await conn.fetchrow(
                    """
                    select id, seq, title, field_names, css, templates, snapshot
                      from deck_versions
                     where deck_id = $1 and user_id = $2
                     order by seq desc
                     limit 1
                    """,
                    deck_uuid,
                    user_id,
                )
            if not ver:
                return None

            field_names_json = ver["field_names"] if isinstance(ver["field_names"], str) else json.dumps(ver["field_names"] or [], ensure_ascii=False)
            templates_json = ver["templates"] if isinstance(ver["templates"], str) else json.dumps(ver["templates"] or [], ensure_ascii=False)

            await conn.execute(
                """
                update decks
                   set title = $3,
                       field_names = $4::jsonb,
                       css = $5,
                       templates = $6::jsonb,
                       updated_at = now()
                 where id = $1 and user_id = $2
                """,
                deck_uuid,
                user_id,
                ver["title"],
                field_names_json,
                ver["css"] or "",
                templates_json,
            )

            snap_list = json.loads(ver["snapshot"]) if isinstance(ver["snapshot"], str) else (ver["snapshot"] or [])
            await conn.execute("delete from notes where deck_id = $1", deck_uuid)
            if snap_list:
                records = [
                    (
                        _uuid(item["id"], "card"),
                        deck_uuid,
                        str(_uuid(item["id"], "card")),
                        json.dumps(item.get("values") or {}, ensure_ascii=False),
                        pos,
                    )
                    for pos, item in enumerate(snap_list)
                ]
                await conn.executemany(
                    """
                    insert into notes (id, deck_id, guid, field_values, position)
                    values ($1, $2, $3, $4::jsonb, $5)
                    """,
                    records,
                )

            await conn.execute(
                "delete from deck_versions where deck_id = $1 and user_id = $2 and seq >= $3",
                deck_uuid,
                user_id,
                ver["seq"],
            )
            remaining = int(
                await conn.fetchval(
                    "select count(*) from deck_versions where deck_id = $1 and user_id = $2",
                    deck_uuid,
                    user_id,
                )
                or 0
            )

    restored_deck = await get_deck(user_id, deck_id)
    return {
        "deck": restored_deck,
        "restored_version_id": str(ver["id"]),
        "history_count": remaining,
    }


def _uuid(value: str, what: str) -> str:
    import uuid as _uuid_mod
    try:
        return str(_uuid_mod.UUID(str(value)))
    except (TypeError, ValueError):
        # Нехай буде 422, а не 500: клієнт надіслав не те, що очікували.
        raise HTTPException(status_code=422, detail=f"Невірний {what} id: {value!r}")


_user_chains_table_ready = False


async def _ensure_user_model_chains_table(conn_or_pool: Any) -> None:
    global _user_chains_table_ready
    if _user_chains_table_ready:
        return
    await conn_or_pool.execute(
        """
        CREATE TABLE IF NOT EXISTS public.user_model_chains (
            user_id    text        PRIMARY KEY,
            models     jsonb       NOT NULL DEFAULT '[]'::jsonb,
            updated_at timestamptz NOT NULL DEFAULT now()
        );
        """
    )
    _user_chains_table_ready = True


def _parse_user_model_chains_payload(raw: Any) -> dict[str, list[dict[str, Any]]]:
    """Парсить JSONB user_model_chains у словник {brain_mode: [{name, enabled}, ...]}.

    Підтримує як новий формат {"version": 2, "modes": {...}}, так і старий (простий масив -> universal).
    """
    parsed = json.loads(raw) if isinstance(raw, str) else raw
    if isinstance(parsed, list):
        items = [
            {"name": str(item.get("name", "")), "enabled": bool(item.get("enabled", True))}
            for item in parsed
            if isinstance(item, dict) and item.get("name")
        ]
        return {"universal": items} if items else {}
    if isinstance(parsed, dict):
        modes_raw = parsed.get("modes") if isinstance(parsed.get("modes"), dict) else parsed
        result: dict[str, list[dict[str, Any]]] = {}
        for mode_key, entries in modes_raw.items():
            if not isinstance(entries, list):
                continue
            cleaned = [
                {"name": str(item.get("name", "")), "enabled": bool(item.get("enabled", True))}
                for item in entries
                if isinstance(item, dict) and item.get("name")
            ]
            if cleaned:
                result[str(mode_key).strip().lower()] = cleaned
        return result
    return {}


async def get_all_user_model_chains(user_id: str) -> dict[str, list[dict[str, Any]]]:
    """Повертає всі збережені пер-режимні ланцюжки користувача."""
    if not user_id:
        return {}
    pool = await get_pool()
    await _ensure_user_model_chains_table(pool)
    row = await pool.fetchrow(
        "select models from public.user_model_chains where user_id = $1",
        str(user_id),
    )
    if not row:
        return {}
    return _parse_user_model_chains_payload(row["models"])


async def get_user_model_chain(
    user_id: str,
    brain_mode: str = "universal",
) -> list[dict[str, Any]] | None:
    """Повертає збережений порядок моделей користувача для режиму або None (авто-пресет)."""
    if not user_id:
        return None
    mode = (brain_mode or "universal").strip().lower()
    all_chains = await get_all_user_model_chains(user_id)
    chain = all_chains.get(mode)
    return chain if chain else None


async def set_user_model_chain(
    user_id: str,
    models: list[dict[str, Any]],
    brain_mode: str = "universal",
) -> list[dict[str, Any]]:
    """Зберігає кастомний порядок та активність моделей користувача для конкретного режиму."""
    pool = await get_pool()
    await _ensure_user_model_chains_table(pool)
    mode = (brain_mode or "universal").strip().lower()
    existing = await get_all_user_model_chains(user_id)
    cleaned = [
        {"name": str(m["name"]), "enabled": bool(m.get("enabled", True))}
        for m in models
        if isinstance(m, dict) and m.get("name")
    ]
    existing[mode] = cleaned
    payload = json.dumps({"version": 2, "modes": existing}, ensure_ascii=False)
    await pool.execute(
        """
        insert into public.user_model_chains (user_id, models, updated_at)
        values ($1, $2::jsonb, now())
        on conflict (user_id) do update
            set models = excluded.models,
                updated_at = now()
        """,
        str(user_id),
        payload,
    )
    return cleaned


async def delete_user_model_chain(
    user_id: str,
    brain_mode: str | None = None,
) -> bool:
    """Видаляє кастомний ланцюжок для одного режиму або всіх режимів (повертає до базового пресету)."""
    pool = await get_pool()
    await _ensure_user_model_chains_table(pool)
    if brain_mode:
        mode = brain_mode.strip().lower()
        existing = await get_all_user_model_chains(user_id)
        if mode not in existing:
            return False
        existing.pop(mode, None)
        if not existing:
            status = await pool.execute(
                "delete from public.user_model_chains where user_id = $1",
                str(user_id),
            )
            return isinstance(status, str) and status != "DELETE 0"
        payload = json.dumps({"version": 2, "modes": existing}, ensure_ascii=False)
        await pool.execute(
            """
            update public.user_model_chains
               set models = $2::jsonb,
                   updated_at = now()
             where user_id = $1
            """,
            str(user_id),
            payload,
        )
        return True

    status = await pool.execute(
        "delete from public.user_model_chains where user_id = $1",
        str(user_id),
    )
    return isinstance(status, str) and status != "DELETE 0"


# --- ПІДПИСКИ ТА БІЛІНГ (FREE / PRO) ---

def _subscription_to_dict(row: asyncpg.Record) -> dict[str, Any]:
    return {
        "userId": str(row["user_id"]),
        "plan": row["plan"],
        "status": row["status"],
        "billingCycle": row["billing_cycle"],
        "provider": row["provider"],
        "providerCustomerId": row["provider_customer_id"],
        "providerSubscriptionId": row["provider_subscription_id"],
        "currentPeriodStart": row["current_period_start"],
        "currentPeriodEnd": row["current_period_end"],
        "cancelAtPeriodEnd": bool(row["cancel_at_period_end"]),
        "createdAt": row["created_at"],
        "updatedAt": row["updated_at"],
    }


async def get_subscription(user_id: str) -> dict[str, Any] | None:
    """Повертає запис підписки користувача або None."""
    db_exec = await _get_executor()
    row = await db_exec.fetchrow(
        """
        select user_id, plan, status, billing_cycle, provider,
               provider_customer_id, provider_subscription_id,
               current_period_start, current_period_end,
               cancel_at_period_end, created_at, updated_at
          from public.subscriptions
         where user_id = $1::uuid
        """,
        str(user_id),
    )
    return _subscription_to_dict(row) if row else None


async def upsert_subscription(
    user_id: str,
    *,
    plan: str,
    status: str,
    billing_cycle: str | None = None,
    provider: str | None = None,
    provider_customer_id: str | None = None,
    provider_subscription_id: str | None = None,
    current_period_start: datetime | None = None,
    current_period_end: datetime | None = None,
    cancel_at_period_end: bool = False,
) -> dict[str, Any]:
    """Створює або оновлює підписку користувача."""
    db_exec = await _get_executor()
    row = await db_exec.fetchrow(
        """
        insert into public.subscriptions (
            user_id, plan, status, billing_cycle, provider,
            provider_customer_id, provider_subscription_id,
            current_period_start, current_period_end, cancel_at_period_end
        )
        values ($1::uuid, $2, $3, $4, $5, $6, $7, $8, $9, $10)
        on conflict (user_id) do update
            set plan = excluded.plan,
                status = excluded.status,
                billing_cycle = excluded.billing_cycle,
                provider = excluded.provider,
                provider_customer_id = coalesce(excluded.provider_customer_id, public.subscriptions.provider_customer_id),
                provider_subscription_id = coalesce(excluded.provider_subscription_id, public.subscriptions.provider_subscription_id),
                current_period_start = excluded.current_period_start,
                current_period_end = excluded.current_period_end,
                cancel_at_period_end = excluded.cancel_at_period_end,
                updated_at = now()
        returning user_id, plan, status, billing_cycle, provider,
                  provider_customer_id, provider_subscription_id,
                  current_period_start, current_period_end,
                  cancel_at_period_end, created_at, updated_at
        """,
        str(user_id),
        plan,
        status,
        billing_cycle,
        provider,
        provider_customer_id,
        provider_subscription_id,
        current_period_start,
        current_period_end,
        cancel_at_period_end,
    )
    assert row is not None
    return _subscription_to_dict(row)


async def set_subscription_cancel_at_period_end(
    user_id: str,
    cancel: bool,
) -> dict[str, Any] | None:
    """Позначає підписку як скасовану наприкінці оплаченого періоду."""
    db_exec = await _get_executor()
    row = await db_exec.fetchrow(
        """
        update public.subscriptions
           set cancel_at_period_end = $2,
               status = case when $2 and status = 'active' then 'canceled' else status end,
               updated_at = now()
         where user_id = $1::uuid
        returning user_id, plan, status, billing_cycle, provider,
                  provider_customer_id, provider_subscription_id,
                  current_period_start, current_period_end,
                  cancel_at_period_end, created_at, updated_at
        """,
        str(user_id),
        cancel,
    )
    return _subscription_to_dict(row) if row else None


async def get_usage_count(user_id: str, period_key: str) -> int:
    """Повертає кількість використаних генерацій користувача за період."""
    pool = await get_pool()
    val = await pool.fetchval(
        """
        select generations_used
          from public.billing_usage
         where user_id = $1::uuid and period_key = $2
        """,
        str(user_id),
        period_key,
    )
    return int(val or 0)


async def increment_usage_if_under_limit(
    user_id: str,
    period_key: str,
    limit: int,
) -> tuple[bool, int]:
    """Атомарно інкрементує лічильник генерацій, якщо не перевищено ліміт."""
    pool = await get_pool()
    async with pool.acquire() as con, con.transaction():
        await con.execute(
            """
            insert into public.billing_usage (user_id, period_key, generations_used)
            values ($1::uuid, $2, 0)
            on conflict (user_id, period_key) do nothing
            """,
            str(user_id),
            period_key,
        )
        row = await con.fetchrow(
            """
            select generations_used
              from public.billing_usage
             where user_id = $1::uuid and period_key = $2
             for update
            """,
            str(user_id),
            period_key,
        )
        current = int(row["generations_used"]) if row else 0
        if current >= limit:
            return False, current
        updated = await con.fetchval(
            """
            update public.billing_usage
               set generations_used = generations_used + 1,
                   updated_at = now()
             where user_id = $1::uuid and period_key = $2
            returning generations_used
            """,
            str(user_id),
            period_key,
        )
        return True, int(updated or (current + 1))


async def decrement_usage(user_id: str, period_key: str) -> int:
    """Повертає 1 генерацію при помилці або скасуванні запиту (мінімум 0)."""
    pool = await get_pool()
    val = await pool.fetchval(
        """
        update public.billing_usage
           set generations_used = greatest(0, generations_used - 1),
               updated_at = now()
         where user_id = $1::uuid and period_key = $2
        returning generations_used
        """,
        str(user_id),
        period_key,
    )
    return int(val or 0)


async def record_payment_event(
    provider: str,
    provider_event_id: str,
    event_type: str,
    payload: dict[str, Any],
    user_id: str | None = None,
) -> bool:
    """Записує платіжний вебхук ідемпотентно. Повертає False, якщо вже оброблено."""
    db_exec = await _get_executor()
    raw_payload = json.dumps(payload, ensure_ascii=False, default=str)
    inserted_id = await db_exec.fetchval(
        """
        insert into public.payment_events (provider, provider_event_id, user_id, event_type, payload)
        values ($1, $2, $3::uuid, $4, $5::jsonb)
        on conflict (provider, provider_event_id) do nothing
        returning id
        """,
        provider,
        provider_event_id,
        str(user_id) if user_id else None,
        event_type,
        raw_payload,
    )
    return inserted_id is not None


async def upsert_provider_link(
    user_id: str,
    provider: str,
    external_user_id: str,
    external_email: str | None = None,
    external_username: str | None = None,
) -> None:
    """Зберігає прив'язку локального user_id до зовнішнього акаунта Patreon / Telegram."""
    async with transaction():
        db_exec = await _get_executor()
        await db_exec.execute(
            """
            delete from public.provider_links
             where provider = $2
               and external_user_id = $3
               and user_id <> $1::uuid
            """,
            str(user_id),
            provider,
            str(external_user_id),
        )
        await db_exec.execute(
            """
            insert into public.provider_links (
                user_id, provider, external_user_id, external_email, external_username
            )
            values ($1::uuid, $2, $3, $4, $5)
            on conflict (user_id, provider) do update
                set external_user_id = excluded.external_user_id,
                    external_email = coalesce(excluded.external_email, public.provider_links.external_email),
                    external_username = coalesce(excluded.external_username, public.provider_links.external_username),
                    linked_at = now()
            """,
            str(user_id),
            provider,
            str(external_user_id),
            external_email,
            external_username,
        )


async def get_provider_link(user_id: str, provider: str) -> dict[str, Any] | None:
    """Повертає прив'язку провайдера для user_id або None."""
    db_exec = await _get_executor()
    row = await db_exec.fetchrow(
        """
        select user_id, provider, external_user_id, external_email, external_username, linked_at
          from public.provider_links
         where user_id = $1::uuid and provider = $2
        """,
        str(user_id),
        provider,
    )
    if not row:
        return None
    return {
        "userId": str(row["user_id"]),
        "provider": row["provider"],
        "externalUserId": row["external_user_id"],
        "externalEmail": row["external_email"],
        "externalUsername": row["external_username"],
        "linkedAt": row["linked_at"],
    }


async def find_user_id_by_provider_link(provider: str, external_user_id: str) -> str | None:
    """Шукає user_id за зовнішнім ID у Patreon / Telegram."""
    db_exec = await _get_executor()
    val = await db_exec.fetchval(
        """
        select user_id::text
          from public.provider_links
         where provider = $1 and external_user_id = $2
        """,
        provider,
        str(external_user_id),
    )
    return str(val) if val else None


async def find_user_id_by_auth_email(email: str) -> str | None:
    """Шукає user_id у auth.users за email (для автоматичного зв'язування Patreon webhook)."""
    cleaned = (email or "").strip().lower()
    if not cleaned:
        return None
    db_exec = await _get_executor()
    val = await db_exec.fetchval(
        """
        select id::text
          from auth.users
         where lower(email) = $1
         limit 1
        """,
        cleaned,
    )
    return str(val) if val else None


_telegram_prefs_table_ready = False


async def _ensure_telegram_prefs_table(conn_or_pool: Any) -> None:
    """Гарантує існування таблиці мовних налаштувань користувачів Telegram-бота."""
    global _telegram_prefs_table_ready
    if _telegram_prefs_table_ready:
        return
    await conn_or_pool.execute(
        """
        CREATE TABLE IF NOT EXISTS public.telegram_user_prefs (
            telegram_user_id text PRIMARY KEY,
            language text NOT NULL DEFAULT 'en',
            updated_at timestamptz NOT NULL DEFAULT now()
        );
        ALTER TABLE public.telegram_user_prefs ENABLE ROW LEVEL SECURITY;
        """
    )
    _telegram_prefs_table_ready = True


async def get_telegram_user_lang(telegram_user_id: str) -> str | None:
    """Повертає збережену мову Telegram-бота для користувача або None."""
    cleaned = (telegram_user_id or "").strip()
    if not cleaned:
        return None
    pool = await get_pool()
    await _ensure_telegram_prefs_table(pool)
    row = await pool.fetchrow(
        "select language from public.telegram_user_prefs where telegram_user_id = $1",
        cleaned,
    )
    return str(row["language"]) if row else None


async def set_telegram_user_lang(telegram_user_id: str, language: str) -> None:
    """Зберігає вибрану мову Telegram-бота для користувача."""
    cleaned = (telegram_user_id or "").strip()
    if not cleaned:
        return
    pool = await get_pool()
    await _ensure_telegram_prefs_table(pool)
    await pool.execute(
        """
        insert into public.telegram_user_prefs (telegram_user_id, language, updated_at)
        values ($1, $2, now())
        on conflict (telegram_user_id) do update
           set language = excluded.language,
               updated_at = now()
        """,
        cleaned,
        str(language),
    )
