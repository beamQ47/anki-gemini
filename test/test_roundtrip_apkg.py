"""Roundtrip tests for lossless multi-field cards and .apkg SQLite export."""

import io
import json
import os
import sqlite3
import sys
import tempfile
import uuid
import zipfile

from fastapi.testclient import TestClient

ROOT_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if ROOT_DIR not in sys.path:
    sys.path.insert(0, ROOT_DIR)

from api.dependencies import current_user_id
from main import app
from services.json_repair import normalize_cards_for_frontend, parse_reply


def _read_apkg_sqlite(apkg_bytes: bytes) -> tuple[dict, list[tuple], dict]:
    """Unzip .apkg in memory and inspect SQLite collection.anki2."""
    with zipfile.ZipFile(io.BytesIO(apkg_bytes), "r") as zf:
        assert "collection.anki2" in zf.namelist()
        db_bytes = zf.read("collection.anki2")

    fd, temp_db_path = tempfile.mkstemp(suffix=".anki2")
    os.close(fd)
    try:
        with open(temp_db_path, "wb") as f:
            f.write(db_bytes)
        conn = sqlite3.connect(temp_db_path)
        try:
            col_row = conn.execute("SELECT models, decks FROM col LIMIT 1").fetchone()
            assert col_row is not None
            models = json.loads(col_row[0])
            decks = json.loads(col_row[1])
            notes = conn.execute("SELECT guid, flds FROM notes").fetchall()
            return models, notes, decks
        finally:
            conn.close()
    finally:
        if os.path.exists(temp_db_path):
            os.remove(temp_db_path)


def test_normalize_cards_preserves_all_five_custom_fields() -> None:
    raw_gemini_json = json.dumps(
        {
            "deck_name": "Теоретична фізика",
            "model": {
                "fields": ["Питання", "Відповідь", "Формула", "Пояснення", "Джерело"],
                "css": ".card { font-family: Georgia, serif; }",
            },
            "cards": [
                {
                    "fields": {
                        "Питання": "Як формулюється теорема Штейнера?",
                        "Відповідь": "Момент інерції відносно довільної осі",
                        "Формула": "J = J_c + m d^2",
                        "Пояснення": "d — відстань між паралельними осями",
                        "Джерело": "Лекція 3",
                    }
                }
            ],
        },
        ensure_ascii=False,
    )

    parsed = parse_reply(raw_gemini_json)
    assert parsed is not None
    flat_cards = normalize_cards_for_frontend(parsed)
    assert len(flat_cards) == 1
    assert list(flat_cards[0].keys()) == [
        "Питання",
        "Відповідь",
        "Формула",
        "Пояснення",
        "Джерело",
    ]
    assert flat_cards[0]["Формула"] == "J = J_c + m d^2"
    assert flat_cards[0]["Пояснення"] == "d — відстань між паралельними осями"
    assert flat_cards[0]["Джерело"] == "Лекція 3"


def test_export_deck_roundtrip_apkg_contains_all_fields_templates_and_css() -> None:
    app.dependency_overrides[current_user_id] = lambda: "00000000-0000-0000-0000-000000000001"
    try:
        client = TestClient(app)
        field_names = ["Питання", "Відповідь", "Формула", "Пояснення", "Джерело"]
        custom_css = ".card { background: #fdfbf7; }\n.anki-test-custom-accent { color: #d97757; }"
        payload = {
            "deck_id": str(uuid.uuid4()),
            "title": "Механіка Roundtrip",
            "field_names": field_names,
            "css": custom_css,
            "style_name": "Editorial Academic",
            "ancestors": [{"id": str(uuid.uuid4()), "title": "Фізика"}],
            "cards": [
                {
                    "id": str(uuid.uuid4()),
                    "values": {
                        "Питання": "Закон збереження моменту імпульсу?",
                        "Відповідь": "У замкненій системі L = const",
                        "Формула": "\\(L = I \\omega\\)",
                        "Пояснення": "Сума зовнішніх моментів сил дорівнює нулю",
                        "Джерело": "Семінар 4",
                    },
                }
            ],
        }

        resp = client.post("/api/export-deck", json=payload)
        assert resp.status_code == 200, resp.text
        models, notes, decks = _read_apkg_sqlite(resp.content)

        # Every note's SQLite fields (\x1f separated) must contain all 5 values in order
        assert len(notes) == 1
        note_fields = notes[0][1].split("\x1f")
        assert note_fields == [
            "Закон збереження моменту імпульсу?",
            "У замкненій системі L = const",
            "\\(L = I \\omega\\)",
            "Сума зовнішніх моментів сил дорівнює нулю",
            "Семінар 4",
        ]

        # Inspect generated Anki model JSON: flds, tmpls, css
        model_list = list(models.values())
        assert len(model_list) >= 1
        target_model = next(m for m in model_list if [f["name"] for f in m["flds"]] == field_names)
        assert ".anki-field" in target_model["css"]
        assert ".anki-test-custom-accent" in target_model["css"]
        assert "#d97757" in target_model["css"]

        tmpl = target_model["tmpls"][0]
        assert "{{Питання}}" in tmpl["qfmt"]
        for fname in field_names[1:]:
            assert f"{{{{#{fname}}}}}" in tmpl["afmt"]
            assert f"{{{{{fname}}}}}" in tmpl["afmt"]

        deck_names = [d["name"] for d in decks.values()]
        assert "Фізика::Механіка Roundtrip" in deck_names
    finally:
        app.dependency_overrides.clear()


def test_export_subtree_preserves_parent_and_child_cards() -> None:
    app.dependency_overrides[current_user_id] = lambda: "00000000-0000-0000-0000-000000000001"
    try:
        client = TestClient(app)
        root_id = str(uuid.uuid4())
        child_id = str(uuid.uuid4())
        payload = {
            "deck_id": root_id,
            "title": "Основи",
            "field_names": ["Питання", "Відповідь"],
            "cards": [
                {
                    "id": str(uuid.uuid4()),
                    "values": {"Питання": "Корінь Q", "Відповідь": "Корінь A"},
                }
            ],
            "subtree": [
                {
                    "deck_id": child_id,
                    "title": "Підрозділ",
                    "ancestors": [{"id": root_id, "title": "Основи"}],
                    "field_names": ["Термін", "Означення", "Нотатка"],
                    "css": ".card { color: #222; }",
                    "cards": [
                        {
                            "id": str(uuid.uuid4()),
                            "values": {
                                "Термін": "Ентропія",
                                "Означення": "Міра безладу системи",
                                "Нотатка": "S = k ln W",
                            },
                        }
                    ],
                }
            ],
        }

        resp = client.post("/api/export-deck", json=payload)
        assert resp.status_code == 200, resp.text
        _models, notes, decks = _read_apkg_sqlite(resp.content)
        deck_names = [d["name"] for d in decks.values()]
        assert "Основи" in deck_names
        assert "Основи::Підрозділ" in deck_names

        all_fields_lists = [n[1].split("\x1f") for n in notes]
        assert ["Корінь Q", "Корінь A"] in all_fields_lists
        assert ["Ентропія", "Міра безладу системи", "S = k ln W"] in all_fields_lists
    finally:
        app.dependency_overrides.clear()



def test_export_deck_packages_style_media_files_in_apkg(tmp_path) -> None:
    """Експорт .apkg включає локальні медіафайли стилю `/api/style-media/...` і переписує URL у CSS."""
    import services.style_media as style_media

    orig_media_dir = style_media.STYLE_MEDIA_DIR
    style_media.STYLE_MEDIA_DIR = str(tmp_path)
    img_name = "style-bg-sakura.png"
    img_bytes = b"\x89PNG\r\n\x1a\nsakura-image-data"
    (tmp_path / img_name).write_bytes(img_bytes)

    app.dependency_overrides[current_user_id] = lambda: "00000000-0000-0000-0000-000000000001"
    try:
        client = TestClient(app)
        payload = {
            "deck_id": str(uuid.uuid4()),
            "title": "Японська колода",
            "field_names": ["Питання", "Відповідь"],
            "css": f".card {{ background-image: url('/api/style-media/{img_name}'); background-size: cover; }}",
            "style_name": "Sakura",
            "cards": [
                {
                    "id": str(uuid.uuid4()),
                    "values": {"Питання": "桜", "Відповідь": "Сакура"},
                }
            ],
        }
        resp = client.post("/api/export-deck", json=payload)
        assert resp.status_code == 200, resp.text

        with zipfile.ZipFile(io.BytesIO(resp.content)) as zf:
            media_map = json.loads(zf.read("media").decode("utf-8"))
            assert img_name in media_map.values()
            media_key = next(k for k, v in media_map.items() if v == img_name)
            assert zf.read(media_key) == img_bytes

        models, _notes, _decks = _read_apkg_sqlite(resp.content)
        model_css = next(iter(models.values()))["css"]
        assert f"url('{img_name}')" in model_css
        assert "/api/style-media/" not in model_css
    finally:
        app.dependency_overrides.pop(current_user_id, None)
        style_media.STYLE_MEDIA_DIR = orig_media_dir


def test_export_apkg_includes_style_html_shells_and_updates_model_id_on_change() -> None:
    """Експорт .apkg вставляє 4 поля колоди в front_html/back_html зі стилю та змінює model_id при оновленні оформлення."""
    app.dependency_overrides[current_user_id] = lambda: "00000000-0000-0000-0000-000000000001"
    try:
        client = TestClient(app)
        deck_id = str(uuid.uuid4())
        card_id = str(uuid.uuid4())
        fields = ["Термін", "Коротка відповідь", "Ширше пояснення", "Категорія"]
        front_shell = (
            '<svg class="jp-bg-svg" viewBox="0 0 1200 800"><path d="M0 800L600 200L1200 800Z"/></svg>'
            '<div class="card-container">{{CONTENT}}</div>'
        )
        back_shell = (
            '<svg class="jp-bg-svg" viewBox="0 0 1200 800"><path d="M0 800L600 200L1200 800Z"/></svg>'
            '<div class="card-container">{{CONTENT}}</div>'
        )
        css_v1 = ".card { max-width: none; } .jp-bg-svg { position: fixed; inset: 0; } .card-container { position: relative; z-index: 2; }"

        payload_v1 = {
            "deck_id": deck_id,
            "title": "Security-мислення",
            "field_names": fields,
            "css": css_v1,
            "front_html": front_shell,
            "back_html": back_shell,
            "style_name": "Japanese Minka Sunset Glassmorphism",
            "cards": [
                {
                    "id": card_id,
                    "values": {
                        "Термін": "Security-мислення",
                        "Коротка відповідь": "Захист за замовчуванням",
                        "Ширше пояснення": "Аналіз загроз на кожному етапі",
                        "Категорія": "AppSec",
                    },
                }
            ],
        }
        r1 = client.post("/api/export-deck", json=payload_v1)
        assert r1.status_code == 200, r1.text
        models1, _notes1, _decks1 = _read_apkg_sqlite(r1.content)
        mid1, m1 = next(iter(models1.items()))
        qfmt1 = m1["tmpls"][0]["qfmt"]
        afmt1 = m1["tmpls"][0]["afmt"]

        assert '<svg class="jp-bg-svg"' in qfmt1
        assert '<div class="card-container">' in qfmt1
        assert "{{Термін}}" in qfmt1
        assert '<svg class="jp-bg-svg"' in afmt1
        for f in fields:
            assert f"{{{{{f}}}}}" in afmt1
        assert ".jp-bg-svg" in m1["css"]

        # Зміна CSS або front_html того самого стилю має дати інший model_id, щоб Anki Desktop оновив Note Type
        payload_v2 = {**payload_v1, "css": css_v1 + "\n.card-container { border-radius: 28px; }"}
        r2 = client.post("/api/export-deck", json=payload_v2)
        assert r2.status_code == 200, r2.text
        models2, _notes2, _decks2 = _read_apkg_sqlite(r2.content)
        mid2 = next(iter(models2.keys()))
        assert mid1 != mid2, "Зміна оформлення стилю має оновлювати model_id для Anki Desktop"
    finally:
        app.dependency_overrides.pop(current_user_id, None)


def test_export_deck_bundles_style_media_image_into_apkg(tmp_path) -> None:
    """Згенероване зображення з data/style_media/ пакується в .apkg media_files і переписується на локальне ім'я."""
    import services.style_media as style_media

    orig_dir = style_media.STYLE_MEDIA_DIR
    style_media.STYLE_MEDIA_DIR = str(tmp_path)
    img_name = "style-bg-roundtrip123.png"
    img_bytes = b"\x89PNG\r\n\x1a\nfake-image-payload"
    (tmp_path / img_name).write_bytes(img_bytes)

    app.dependency_overrides[current_user_id] = lambda: "00000000-0000-0000-0000-000000000001"
    try:
        client = TestClient(app)
        payload = {
            "deck_id": str(uuid.uuid4()),
            "title": "Sakura Media Export",
            "field_names": ["Питання", "Відповідь"],
            "css": f'.card {{ background-image: url("/api/style-media/{img_name}"); background-size: cover; }}',
            "front_html": '<div class="card-container">{{CONTENT}}</div>',
            "back_html": '<div class="card-container">{{CONTENT}}</div>',
            "style_name": "Sakura Raster",
            "cards": [
                {
                    "id": str(uuid.uuid4()),
                    "values": {"Питання": "Питання 1", "Відповідь": "Відповідь 1"},
                }
            ],
        }
        resp = client.post("/api/export-deck", json=payload)
        assert resp.status_code == 200, resp.text

        models, _notes, _decks = _read_apkg_sqlite(resp.content)
        model = next(iter(models.values()))
        assert f'url("{img_name}")' in model["css"]
        assert "/api/style-media/" not in model["css"]

        with zipfile.ZipFile(io.BytesIO(resp.content), "r") as zf:
            assert "media" in zf.namelist()
            media_map = json.loads(zf.read("media").decode("utf-8"))
            assert img_name in media_map.values()
            media_key = next(k for k, v in media_map.items() if v == img_name)
            assert zf.read(media_key) == img_bytes
    finally:
        style_media.STYLE_MEDIA_DIR = orig_dir
        app.dependency_overrides.pop(current_user_id, None)
