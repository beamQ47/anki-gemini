"""
Стабільні Anki ID.

Чому це окремий модуль, а не функція в main.py: той самий алгоритм
має бути в js/model.js, щоб локальний .apkg (без сервера) і серверний
експорт давали однакові ID. Спільна реалізація — єдина можливість
перевірити, що вони не розійшлися: test/test_ids.py звіряє обидва
проти спільних тестових векторів.

Головне правило: жоден ID не залежить від назви колоди, номера картки
або її вмісту. Інакше перейменування колоди чи редагування питання
створює в Anki нову картку замість оновлення — і колода розмножується.
"""

import hashlib
import re

# Anki зберігає id як 64-бітне ціле. Реальні Anki-id — це,~10 цифр
# (від мілісекундної епохи). Тримаємось того ж діапазону: це вкладається
# в bigint, не виглядає підозріло в TSV і не зіткнеться з майбутніми
# обмеженнями Anki.
_ID_MIN = 1_000_000_000
_ID_SPAN = 9_000_000_000

_UUID_RE = re.compile(
    r"^\{?([0-9a-fA-F]{8})-?([0-9a-fA-F]{4})-?([0-9a-fA-F]{4})-?"
    r"([0-9a-fA-F]{4})-?([0-9a-fA-F]{12})\}?$"
)


class InvalidIdError(ValueError):
    """ID не схожий на UUID. Краще явна помилка, ніж тихий hash від рядка."""


def normalize_uuid(value: str) -> str:
    """Будь-який запис UUID -> канонічний рядок з дефісами, нижній регістр.

    Приймаємо 'deck-<uuid>', '{<uuid>}' і голу hex — міграція старих
    даних має бути терплячою, а не вимагати ручного чищення.
    """
    if not isinstance(value, str):
        raise InvalidIdError(f"ID має бути рядком, отримано {type(value).__name__}")

    text = value.strip()
    # Знімаємо старий префікс на кшталт 'card-'/'deck-'.
    if "-" in text and not _UUID_RE.match(text):
        _, _, tail = text.partition("-")
        if _UUID_RE.match(tail):
            text = tail

    match = _UUID_RE.match(text)
    if not match:
        raise InvalidIdError(f"Не схоже на UUID: {value!r}")
    return "-".join(match.groups()).lower()


def stable_anki_id(uuid_value: str, salt: str) -> int:
    """Детермінований 10-значний Anki-id із UUID.

    salt розділяє простори: deck-id і model-id виходять різними навіть
    для одного UUID, а колоди з однаковими назвами не зливаються.
    """
    canonical = normalize_uuid(uuid_value)
    digest = hashlib.sha256(f"{salt}:{canonical}".encode()).digest()
    return _ID_MIN + (int.from_bytes(digest[:8], "big") % _ID_SPAN)


def deck_anki_id(deck_uuid: str) -> int:
    return stable_anki_id(deck_uuid, "deck")


def model_anki_id(deck_uuid: str) -> int:
    return stable_anki_id(deck_uuid, "model")


def model_name_for(deck_uuid: str) -> str:
    """Назвa моделі без пробілів, стабільна для колоди.

    Anki не любить пробіли в іменах моделей, а назва колоди може їх
    містити — тому беремо з UUID, а не з title.
    """
    return "Model_" + normalize_uuid(deck_uuid).replace("-", "")[:8]


def canonical_model_id(
    field_names: list[str],
    style_name: str | None = None,
    css: str | None = None,
    front_html: str | None = None,
    back_html: str | None = None,
) -> int:
    """Стабільний ID моделі на основі списку полів, стилю та версії оформлення.

    Колоди з однаковими полями та оформленням ділять один model_id в Anki,
    а зміна css/front_html/back_html дає новий ID, щоб Anki Desktop оновив Note Type при імпорті.
    """
    clean_fields = [f.strip().lower() for f in (field_names or []) if f and f.strip()]
    fields_key = ":".join(clean_fields)

    clean_style = (style_name or "").strip().lower()
    design_parts = "\n".join(
        p.strip() for p in (css or "", front_html or "", back_html or "") if p and p.strip()
    )
    design_sig = hashlib.sha256(design_parts.encode("utf-8")).hexdigest()[:8] if design_parts else ""

    if not clean_style and design_sig:
        clean_style = f"css_{design_sig}"

    sig = f"canonical:{fields_key}:{clean_style or 'default'}"
    if design_sig and not clean_style.startswith("css_"):
        sig = f"{sig}:{design_sig}"
    digest = hashlib.sha256(f"model:{sig}".encode()).digest()
    return _ID_MIN + (int.from_bytes(digest[:8], "big") % _ID_SPAN)


def canonical_model_name(
    field_names: list[str],
    style_name: str | None = None,
    css: str | None = None,
) -> str:
    """Зрозуміла і стабільна назва моделі для Anki.

    Наприклад: 'Anki AI Workspace - Неон [3 поля]' або 'Anki AI Workspace - Стандарт [2 поля]'.
    """
    clean_fields = [f.strip() for f in (field_names or []) if f and f.strip()]
    count_label = f"[{len(clean_fields)} полів]" if clean_fields else ""

    raw_style = (style_name or "").strip()
    if raw_style:
        style_label = "".join(
            c for c in raw_style if c.isalnum() or c in (" ", "-", "_")
        ).strip()
    elif css and css.strip():
        css_sig = hashlib.sha256(css.strip().encode("utf-8")).hexdigest()[:6]
        style_label = f"Стиль {css_sig}"
    else:
        style_label = "Стандарт"

    return f"Anki AI Workspace - {style_label} {count_label}".strip()


def note_guid(note_uuid: str) -> str:
    """GUID нотатки = власний UUID нотатки.

    Найпростіше рішення, яке важко зламати: GUID не обчислюється ні з
    чого, а значить не може випадково залежати від вмісту. Унікальність
    гарантує UNIQUE (deck_id, guid) у схемі БД.
    """
    return normalize_uuid(note_uuid)


def sanitize_field_names(names: list[str]) -> list[str]:
    """Прибирає порожні і дубльовані імена, зберігає порядок."""
    cleaned, seen = [], set()
    for raw in names or []:
        name = re.sub(r"[<>{}\[\]#\"']", "", str(raw)).strip()
        if not name or name in seen:
            continue
        seen.add(name)
        cleaned.append(name)
    return cleaned
