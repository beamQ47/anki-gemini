"""Tests for the 3 isolated AI brain modes (universal, style, deck) and version rollback."""

import asyncio
import json
import os
import sys
import uuid

import pytest
from dotenv import load_dotenv
from fastapi.testclient import TestClient

ROOT_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if ROOT_DIR not in sys.path:
    sys.path.insert(0, ROOT_DIR)

load_dotenv(os.path.join(ROOT_DIR, ".env"))

import api.dependencies as auth_deps
import api.routes.chat as chat_route
import db as database
from main import app
from services.deck_editor import run_deck_brain, validate_deck_operations
from services.gemini import ask_ai, get_model_chain_for_mode
from services.process_monitor import ProcessMonitor
from services.style_editor import (
    apply_text_patches,
    encode_css_svg_data_uris,
    find_external_urls,
    run_style_brain,
    validate_template_placeholders,
)
import services.gemini as gemini_svc


def test_model_routing_by_brain_mode() -> None:
    univ = get_model_chain_for_mode("universal")
    style_chain = get_model_chain_for_mode("style")
    deck_chain = get_model_chain_for_mode("deck")
    import_chain = get_model_chain_for_mode("import")

    # universal та style починаються зі Smart-моделей
    assert univ[0] == "gemini-4-hydrogen"
    assert "gemini-2.5-flash-lite" not in univ
    assert "gemini-flash-lite-latest" not in univ
    assert style_chain[0] == "gemini-3-flash-preview"
    assert "gemini-4-hydrogen" in style_chain
    assert not any(m.startswith("gemma-") for m in style_chain)

    # deck та import починаються з Fast-моделей (економія квоти Smart)
    assert deck_chain[0] in ("groq/openai/gpt-oss-20b", "groq/llama-3.1-8b-instant", "gemini-3.1-flash-lite")
    assert import_chain[0] in ("groq/openai/gpt-oss-20b", "gemini-3.1-flash-lite")


def test_style_mode_patches_css_preserves_keyframes_and_placeholders() -> None:
    orig_css = (
        "@keyframes starFall { from { top: 0; } to { top: 100%; } }\n"
        ".card { color: #333333; background: #030712; }\n"
        ".hud-question { font-size: 21px; }"
    )
    style_obj = {
        "id": str(uuid.uuid4()),
        "name": "Космос",
        "css": orig_css,
        "fields": ["Питання", "Відповідь", "Формула"],
        "qfmt": "<div class='q'>{{Питання}}</div>",
        "afmt": "{{FrontSide}}<hr id='answer'>{{Відповідь}}{{#Формула}}{{Формула}}{{/Формула}}",
    }

    async def fake_ask(**kwargs):
        return json.dumps(
            {
                "action": "patch_style",
                "reply": "Змінив колір тексту на білий.",
                "css_patches": [{"search": "color: #333333;", "replace": "color: #ffffff;"}],
                "qfmt_patches": [],
                "afmt_patches": [],
            },
            ensure_ascii=False,
        )

    res = asyncio.run(run_style_brain("зміни колір тексту на білий", style_obj, fake_ask))
    prop = res["style_proposal"]
    assert prop is not None
    assert "color: #ffffff;" in prop["proposed_css"]
    assert "@keyframes starFall" in prop["proposed_css"]
    assert ".hud-question { font-size: 21px; }" in prop["proposed_css"]
    assert prop["proposed_qfmt"] == style_obj["qfmt"]
    assert prop["proposed_afmt"] == style_obj["afmt"]


def test_style_mode_auto_retry_on_missing_search_fragment() -> None:
    style_obj = {
        "id": str(uuid.uuid4()),
        "name": "Неон",
        "css": ".card { color: #e2e8f0; }",
        "fields": ["Питання", "Відповідь"],
        "qfmt": "{{Питання}}",
        "afmt": "{{FrontSide}}<hr id='answer'>{{Відповідь}}",
    }
    calls: list[str] = []

    async def fake_ask(**kwargs):
        calls.append(kwargs["prompt_text"])
        if len(calls) == 1:
            return json.dumps(
                {
                    "action": "patch_style",
                    "reply": "Перша спроба",
                    "css_patches": [{"search": "color: #999999;", "replace": "color: #ffffff;"}],
                }
            )
        return json.dumps(
            {
                "action": "patch_style",
                "reply": "Виправлено після підказки",
                "css_patches": [{"search": "color: #e2e8f0;", "replace": "color: #ffffff;"}],
            }
        )

    res = asyncio.run(run_style_brain("зроби текст білим", style_obj, fake_ask))
    assert len(calls) == 2
    assert "color: #999999;" in calls[1]
    assert res["style_proposal"] is not None
    assert "color: #ffffff;" in res["style_proposal"]["proposed_css"]


def test_style_placeholder_validator_blocks_field_loss() -> None:
    ok, _ = validate_template_placeholders(
        "{{Питання}}",
        "{{Відповідь}}{{#Формула}}{{Формула}}{{/Формула}}",
        "{{Питання}}",
        "{{Відповідь}}",
        ["Питання", "Відповідь", "Формула"],
    )
    assert not ok


def test_deck_mode_batching_25_cards_and_preserving_all_fields() -> None:
    fields = ["Питання", "Відповідь", "Формула", "Пояснення", "Джерело"]
    notes = [
        {
            "id": f"00000000-0000-4000-8000-{i:012d}",
            "values": {
                "Питання": f"Q{i}",
                "Відповідь": f"A{i}",
                "Формула": f"F{i}",
                "Пояснення": f"E{i}",
                "Джерело": f"S{i}",
            },
        }
        for i in range(25)
    ]
    deck_obj = {
        "id": str(uuid.uuid4()),
        "title": "Велика колода",
        "fieldNames": fields,
        "cards": notes,
    }
    monitor = ProcessMonitor(["gemini-3.8-flash"])
    prompts_seen: list[str] = []

    async def fake_ask(**kwargs):
        prompts_seen.append(kwargs["prompt_text"])
        if "Батч 1 з 2" in kwargs["prompt_text"]:
            return json.dumps(
                {
                    "reply": "Оновлено та додано",
                    "operations": [
                        {
                            "op": "update",
                            "note_id": notes[0]["id"],
                            "fields": {"Відповідь": "A0_updated"},
                        },
                        {
                            "op": "add",
                            "fields": {"Питання": "Q25", "Відповідь": "A25", "Формула": "F25"},
                        },
                    ],
                },
                ensure_ascii=False,
            )
        return json.dumps(
            {
                "reply": "Видалено в батчі 2",
                "operations": [{"op": "delete", "note_id": notes[24]["id"]}],
            },
            ensure_ascii=False,
        )

    res = asyncio.run(run_deck_brain("оновіть Q0, додай Q25 і видали Q24", deck_obj, fake_ask, monitor=monitor))
    assert len(prompts_seen) == 2
    assert "Оброблено 25 / 25 карток" == monitor.step_description

    prop = res["deck_proposal"]
    assert prop is not None
    assert prop["updated"] == 1
    assert prop["added"] == 1
    assert prop["deleted"] == 1

    upd_op = next(o for o in prop["operations"] if o["op"] == "update")
    # Unmodified fields (Питання, Формула, Пояснення, Джерело) must be preserved
    assert list(upd_op["fields"].keys()) == fields
    assert upd_op["fields"]["Формула"] == "F0"
    assert upd_op["fields"]["Відповідь"] == "A0_updated"

    add_op = next(o for o in prop["operations"] if o["op"] == "add")
    assert list(add_op["fields"].keys()) == fields
    assert add_op["fields"]["Пояснення"] == ""


def test_universal_mode_passes_last_cards_context() -> None:
    captured: dict = {}

    class FakeModels:
        async def generate_content(self, model=None, config=None, contents=None):
            captured["model"] = model
            captured["contents"] = contents
            return type("R", (), {"text": "Ок"})()

    class FakeClient:
        aio = type("A", (), {"models": FakeModels()})()

    saved_client = gemini_svc.client
    gemini_svc.client = FakeClient()
    try:
        out = asyncio.run(
            ask_ai(
                prompt_text="спрости 1 картку",
                history_list=[],
                file_bytes=None,
                mime_type=None,
                brain_mode="universal",
                last_cards=[{"Питання": "Термін", "Відповідь": "Складне означення"}],
            )
        )
        assert out == "Ок"
        assert captured["model"] == get_model_chain_for_mode("universal")[0]
        assert "[ОСТАННІ_КАРТКИ_ЧАТУ]" in captured["contents"][0]
        assert "Складне означення" in captured["contents"][0]
    finally:
        gemini_svc.client = saved_client


def test_db_version_history_apply_rollback_and_10_limit() -> None:
    """Tests style_versions + deck_versions apply, rollback, and 10-version cap in Postgres."""
    if not (os.getenv("DATABASE_URL") or os.getenv("DB_PASSWORD")):
        pytest.skip("Database credentials are not configured")

    async def _run() -> None:
        pool = await database.get_pool()
        test_user_id = str(uuid.uuid4())
        style_id = str(uuid.uuid4())
        deck_id = str(uuid.uuid4())
        note1_id = str(uuid.uuid4())

        await pool.execute(
            """
            INSERT INTO auth.users (id, email)
            VALUES ($1, $2)
            ON CONFLICT (id) DO NOTHING
            """,
            test_user_id,
            f"brain-test-{test_user_id[:8]}@example.com",
        )

        try:
            await database.create_style(test_user_id, style_id, "Тест-стиль", ".card { color: #111; }")
            await database.create_deck(
                test_user_id,
                deck_id,
                "Тест-колода",
                ["Питання", "Відповідь"],
                ".card { color: #111; }",
                [],
                style_id=style_id,
            )
            await database.replace_notes(
                test_user_id,
                deck_id,
                [{"id": note1_id, "values": {"Питання": "Q1", "Відповідь": "A1"}}],
            )

            # Apply 12 style proposals -> cap must stay at 10 versions
            last_ver_id = ""
            for idx in range(12):
                res = await database.apply_style_proposal(
                    test_user_id,
                    style_id,
                    f".card {{ color: #{idx:03d}; }}",
                    summary=f"step {idx}",
                )
                assert res is not None
                last_ver_id = res["version_id"]
                assert res["history_count"] <= 10
            assert res["history_count"] == 10

            # Rollback restores CSS of step 10 (before step 11 was applied)
            rb = await database.rollback_style(test_user_id, style_id, last_ver_id)
            assert rb is not None
            assert "#010" in rb["style"]["css"]
            assert rb["history_count"] == 9

            # Apply deck operations & rollback
            deck_res = await database.apply_deck_operations(
                test_user_id,
                deck_id,
                [
                    {"op": "update", "note_id": note1_id, "fields": {"Питання": "Q1_new", "Відповідь": "A1_new"}},
                    {"op": "add", "fields": {"Питання": "Q2", "Відповідь": "A2"}},
                ],
                summary="test ops",
            )
            assert deck_res is not None
            assert deck_res["applied"] == {"updated": 1, "added": 1, "deleted": 0}
            assert len(deck_res["deck"]["cards"]) == 2

            deck_rb = await database.rollback_deck(test_user_id, deck_id, deck_res["version_id"])
            assert deck_rb is not None
            assert len(deck_rb["deck"]["cards"]) == 1
            assert deck_rb["deck"]["cards"][0]["values"]["Питання"] == "Q1"
        finally:
            await pool.execute("DELETE FROM auth.users WHERE id = $1", test_user_id)
            await database.close_pool()

    asyncio.run(_run())


def test_style_validator_rejects_external_urls_and_retries() -> None:
    style_obj = {
        "id": str(uuid.uuid4()),
        "name": "Японська",
        "css": ".card { background: #140204; color: #f3e6e8; }",
        "fields": ["Питання", "Відповідь"],
        "qfmt": "{{Питання}}",
        "afmt": "{{FrontSide}}<hr id='answer'>{{Відповідь}}",
    }
    prompts: list[str] = []

    async def fake_retry_to_svg(**kwargs):
        prompts.append(kwargs["prompt_text"])
        if len(prompts) == 1:
            return json.dumps(
                {
                    "action": "patch_style",
                    "reply": "Додав сакуру",
                    "css_patches": [
                        {
                            "search": ".card { background: #140204; color: #f3e6e8; }",
                            "replace": ".card { background: #140204 url('https://svgsilh.com/svg/sakura.svg'); color: #f3e6e8; }",
                        }
                    ],
                }
            )
        return json.dumps(
            {
                "action": "patch_style",
                "reply": "Додав вбудовану сакуру",
                "css_patches": [],
                "qfmt_patches": [
                    {
                        "search": "{{Питання}}",
                        "replace": '<svg class="decor-bg" viewBox="0 0 100 100"><circle cx="50" cy="50" r="20" fill="#ff8fab"/></svg><div class="card-content">{{Питання}}</div>',
                    }
                ],
            }
        )

    res = asyncio.run(run_style_brain("додай сакуру на фон", style_obj, fake_retry_to_svg))
    assert len(prompts) == 2
    assert "svgsilh.com" in prompts[1]
    assert res["style_proposal"] is not None
    assert "<svg" in res["style_proposal"]["proposed_qfmt"]
    assert not find_external_urls(res["style_proposal"]["proposed_css"])

    # If external URL persists after retry, it must be rejected
    async def fake_always_external(**kwargs):
        return json.dumps(
            {
                "action": "patch_style",
                "reply": "Зовнішній URL",
                "css_patches": [
                    {
                        "search": ".card { background: #140204; color: #f3e6e8; }",
                        "replace": ".card { background: url('https://unsplash.com/photo.jpg'); }",
                    }
                ],
            }
        )

    rejected = asyncio.run(run_style_brain("додай фото", style_obj, fake_always_external))
    assert rejected["style_proposal"] is None
    assert "зовнішній URL" in rejected["reply"]


def test_style_svg_data_uri_auto_base64_encoding() -> None:
    import base64

    raw_css = '.card::before { background-image: url("data:image/svg+xml;utf8,<svg xmlns=\\"http://www.w3.org/2000/svg\\" viewBox=\\"0 0 10 10\\"><circle fill=\\"#ff8fab\\" cx=\\"5\\" cy=\\"5\\" r=\\"4\\"/></svg>"); }'
    encoded = encode_css_svg_data_uris(raw_css)
    assert "data:image/svg+xml;base64," in encoded
    assert "#ff8fab" not in encoded  # '#' must be inside base64, never raw in CSS URI

    b64_part = encoded.split("data:image/svg+xml;base64,", 1)[1].split('"', 1)[0]
    decoded_svg = base64.b64decode(b64_part).decode("utf-8")
    assert "<svg" in decoded_svg and "#ff8fab" in decoded_svg


def test_style_mode_runs_non_lite_model_with_8192_output_tokens() -> None:
    from services.process_monitor import get_monitor

    captured: dict = {}

    class FakeModels:
        async def generate_content(self, model=None, config=None, contents=None):
            captured["model"] = model
            captured["config"] = config
            return type("R", (), {"text": '{"action":"answer_only","reply":"ok"}'})()

    saved_client = gemini_svc.client
    gemini_svc.client = type("C", (), {"aio": type("A", (), {"models": FakeModels()})()})()
    try:
        asyncio.run(
            ask_ai(
                prompt_text="додай пагоду",
                history_list=[],
                file_bytes=None,
                mime_type=None,
                brain_mode="style",
            )
        )
        assert "lite" not in captured["model"].lower()
        assert captured["model"] == "gemini-3-flash-preview"
        assert captured["config"].max_output_tokens == 8192
        assert get_monitor().last_model == "gemini-3-flash-preview"
    finally:
        gemini_svc.client = saved_client


def test_deck_10_to_3_apply_rollback_three_cycles_and_10_version_cap() -> None:
    """3 consecutive cycles of (10 cards -> apply(update+del8+add1=3) -> rollback) must always restore exact 10 cards."""
    if not (os.getenv("DATABASE_URL") or os.getenv("DB_PASSWORD")):
        pytest.skip("Database credentials are not configured")

    async def _run() -> None:
        pool = await database.get_pool()
        test_user_id = str(uuid.uuid4())
        style_id = str(uuid.uuid4())
        deck_id = str(uuid.uuid4())
        original_notes = [
            {
                "id": str(uuid.uuid4()),
                "values": {
                    "Питання": f"Оригінальне питання {i}",
                    "Відповідь": f"Оригінальна відповідь {i}",
                },
            }
            for i in range(10)
        ]

        await pool.execute(
            "INSERT INTO auth.users (id, email) VALUES ($1, $2) ON CONFLICT (id) DO NOTHING",
            test_user_id,
            f"cycle-test-{test_user_id[:8]}@example.com",
        )

        try:
            await database.create_style(test_user_id, style_id, "Цикл-стиль", ".card { color: #111; }")
            await database.create_deck(
                test_user_id,
                deck_id,
                "Колода 10->3",
                ["Питання", "Відповідь"],
                ".card { color: #111; }",
                [],
                style_id=style_id,
            )
            await database.replace_notes(test_user_id, deck_id, original_notes)

            proposal_ops = [
                {
                    "op": "update",
                    "note_id": original_notes[0]["id"],
                    "fields": {"Питання": "Змінене Q0", "Відповідь": "Змінене A0"},
                },
                *[{"op": "delete", "note_id": original_notes[i]["id"]} for i in range(2, 10)],
                {"op": "add", "fields": {"Питання": "Нова картка зі зміни", "Відповідь": "Нова відповідь"}},
            ]

            for cycle in range(3):
                applied = await database.apply_deck_operations(
                    test_user_id, deck_id, proposal_ops, summary=f"cycle {cycle}"
                )
                assert applied is not None
                assert applied["applied"] == {"updated": 1, "added": 1, "deleted": 8}
                assert len(applied["deck"]["cards"]) == 3

                rolled = await database.rollback_deck(test_user_id, deck_id, applied["version_id"])
                assert rolled is not None
                restored_cards = rolled["deck"]["cards"]
                assert len(restored_cards) == 10, f"cycle {cycle} expected 10 cards, got {len(restored_cards)}"
                assert [c["id"] for c in restored_cards] == [n["id"] for n in original_notes]
                assert [c["values"] for c in restored_cards] == [n["values"] for n in original_notes]
                assert not any("Нова картка" in c["values"]["Питання"] for c in restored_cards)
                assert rolled["history_count"] == 0

            # Style 3-cycle apply -> rollback
            for cycle in range(3):
                s_applied = await database.apply_style_proposal(
                    test_user_id, style_id, f".card {{ color: #fff; /* c{cycle} */ }}", summary=f"s{cycle}"
                )
                assert s_applied is not None
                assert "#fff" in s_applied["style"]["css"]
                s_rolled = await database.rollback_style(test_user_id, style_id, s_applied["version_id"])
                assert s_rolled is not None
                assert s_rolled["style"]["css"] == ".card { color: #111; }"
                assert s_rolled["history_count"] == 0

            # Deck version cap at 10
            for idx in range(12):
                cap_res = await database.apply_deck_operations(
                    test_user_id,
                    deck_id,
                    [{"op": "update", "note_id": original_notes[0]["id"], "fields": {"Питання": f"Q0_{idx}", "Відповідь": "A0"}}],
                    summary=f"cap {idx}",
                )
                assert cap_res is not None
                assert cap_res["history_count"] <= 10
            assert cap_res["history_count"] == 10
        finally:
            await pool.execute("DELETE FROM auth.users WHERE id = $1", test_user_id)
            await database.close_pool()

    asyncio.run(_run())


def test_style_validator_rejects_external_urls_and_retries() -> None:
    style_obj = {
        "id": str(uuid.uuid4()),
        "name": "Японська",
        "css": ".card { background: #140204; color: #f3e6e8; }",
        "fields": ["Питання", "Відповідь"],
        "qfmt": "{{Питання}}",
        "afmt": "{{FrontSide}}<hr id='answer'>{{Відповідь}}",
    }
    prompts: list[str] = []

    async def fake_retry_to_svg(**kwargs):
        prompts.append(kwargs["prompt_text"])
        if len(prompts) == 1:
            return json.dumps(
                {
                    "action": "patch_style",
                    "reply": "Додав сакуру",
                    "css_patches": [
                        {
                            "search": ".card { background: #140204; color: #f3e6e8; }",
                            "replace": ".card { background: #140204 url('https://svgsilh.com/svg/sakura.svg'); color: #f3e6e8; }",
                        }
                    ],
                }
            )
        return json.dumps(
            {
                "action": "patch_style",
                "reply": "Додав вбудовану сакуру",
                "css_patches": [],
                "qfmt_patches": [
                    {
                        "search": "{{Питання}}",
                        "replace": '<svg class="decor-bg" viewBox="0 0 100 100"><circle cx="50" cy="50" r="20" fill="#ff8fab"/></svg><div class="card-content">{{Питання}}</div>',
                    }
                ],
            }
        )

    res = asyncio.run(run_style_brain("додай сакуру на фон", style_obj, fake_retry_to_svg))
    assert len(prompts) == 2
    assert "svgsilh.com" in prompts[1]
    assert res["style_proposal"] is not None
    assert "<svg" in res["style_proposal"]["proposed_qfmt"]
    assert not find_external_urls(res["style_proposal"]["proposed_css"])

    # If external URL persists after retry, it must be rejected
    async def fake_always_external(**kwargs):
        return json.dumps(
            {
                "action": "patch_style",
                "reply": "Зовнішній URL",
                "css_patches": [
                    {
                        "search": ".card { background: #140204; color: #f3e6e8; }",
                        "replace": ".card { background: url('https://unsplash.com/photo.jpg'); }",
                    }
                ],
            }
        )

    rejected = asyncio.run(run_style_brain("додай фото", style_obj, fake_always_external))
    assert rejected["style_proposal"] is None
    assert "зовнішній URL" in rejected["reply"]


def test_style_svg_data_uri_auto_base64_encoding() -> None:
    import base64

    raw_css = '.card::before { background-image: url("data:image/svg+xml;utf8,<svg xmlns=\\"http://www.w3.org/2000/svg\\" viewBox=\\"0 0 10 10\\"><circle fill=\\"#ff8fab\\" cx=\\"5\\" cy=\\"5\\" r=\\"4\\"/></svg>"); }'
    encoded = encode_css_svg_data_uris(raw_css)
    assert "data:image/svg+xml;base64," in encoded
    assert "#ff8fab" not in encoded  # '#' must be inside base64, never raw in CSS URI

    b64_part = encoded.split("data:image/svg+xml;base64,", 1)[1].split('"', 1)[0]
    decoded_svg = base64.b64decode(b64_part).decode("utf-8")
    assert "<svg" in decoded_svg and "#ff8fab" in decoded_svg


def test_style_mode_runs_non_lite_model_with_8192_output_tokens() -> None:
    from services.process_monitor import get_monitor

    captured: dict = {}

    class FakeModels:
        async def generate_content(self, model=None, config=None, contents=None):
            captured["model"] = model
            captured["config"] = config
            return type("R", (), {"text": '{"action":"answer_only","reply":"ok"}'})()

    saved_client = gemini_svc.client
    gemini_svc.client = type("C", (), {"aio": type("A", (), {"models": FakeModels()})()})()
    try:
        asyncio.run(
            ask_ai(
                prompt_text="додай пагоду",
                history_list=[],
                file_bytes=None,
                mime_type=None,
                brain_mode="style",
            )
        )
        assert "lite" not in captured["model"].lower()
        assert captured["model"] == "gemini-3-flash-preview"
        assert captured["config"].max_output_tokens == 8192
        assert get_monitor().last_model == "gemini-3-flash-preview"
    finally:
        gemini_svc.client = saved_client



@pytest.mark.asyncio
async def test_stream_first_byte_timeout_fallbacks_and_records_honest_latency():
    """Зависання першого байту на моделі 1 -> швидкий фолбек на модель 2 і чесний latency_ms > 0."""
    import services.gemini as gemini_svc
    from services.process_monitor import get_monitor

    saved_client = gemini_svc.client
    saved_chain = list(gemini_svc.MODEL_CHAIN)
    saved_fb_timeout = gemini_svc.FIRST_BYTE_TIMEOUT_SEC
    saved_att_timeout = gemini_svc.ATTEMPT_TIMEOUT_SEC

    def _chunk(text: str = "", thought: str = ""):
        parts = []
        if thought:
            parts.append(type("P", (), {"text": thought, "thought": True})())
        if text:
            parts.append(type("P", (), {"text": text, "thought": False})())
        cand = type("Cand", (), {"content": type("Cont", (), {"parts": parts})()})()
        return type("Chunk", (), {"candidates": [cand], "usage_metadata": None})()

    class _FakeStreamModels:
        async def generate_content_stream(self, model=None, config=None, contents=None):
            if model == "gemini-3-flash-preview":
                async def _hung():
                    await asyncio.sleep(0.4)
                    yield _chunk(text="пізно")
                return _hung()

            async def _ok():
                await asyncio.sleep(0.04)
                yield _chunk(thought="Аналізую запит користувача...")
                yield _chunk(text="Готова відповідь другої моделі")
            return _ok()

    gemini_svc.client = type("C", (), {"aio": type("A", (), {"models": _FakeStreamModels()})()})()
    gemini_svc.MODEL_CHAIN = ["gemini-3-flash-preview", "gemini-3.6-flash"]
    gemini_svc.FIRST_BYTE_TIMEOUT_SEC = 0.08
    gemini_svc.ATTEMPT_TIMEOUT_SEC = 1.0

    try:
        reply = await gemini_svc.ask_ai("Привіт", [], None, None, user_id="u-stream-1", brain_mode="style")
        assert reply == "Готова відповідь другої моделі"

        mon = get_monitor()
        status = mon.get_status("u-stream-1")
        assert status["last_model"] == "gemini-3.6-flash"
        assert status["last_latency_ms"] >= 30
        assert mon.last_thoughts == "Аналізую запит користувача..."

        by_name = {m["name"]: m for m in status["model_statuses"]}
        assert by_name["gemini-3-flash-preview"]["state"] == "failed"
        assert "таймаут" in (by_name["gemini-3-flash-preview"]["reason"] or "")
        assert by_name["gemini-3.6-flash"]["state"] == "success"
        assert by_name["gemini-3.6-flash"]["latency_ms"] >= 30
    finally:
        gemini_svc.client = saved_client
        gemini_svc.MODEL_CHAIN = saved_chain
        gemini_svc.FIRST_BYTE_TIMEOUT_SEC = saved_fb_timeout
        gemini_svc.ATTEMPT_TIMEOUT_SEC = saved_att_timeout


@pytest.mark.asyncio
async def test_stream_extracts_thoughts_and_sets_include_thoughts():
    """Перевіряє, що ThinkingConfig(include_thoughts=True) передається і думки витягуються зі стріму."""
    import services.gemini as gemini_svc
    from services.process_monitor import get_monitor

    saved_client = gemini_svc.client
    saved_chain = list(gemini_svc.MODEL_CHAIN)
    captured_configs = []

    def _chunk(text: str = "", thought: str = ""):
        parts = []
        if thought:
            parts.append(type("P", (), {"text": thought, "thought": True})())
        if text:
            parts.append(type("P", (), {"text": text, "thought": False})())
        cand = type("Cand", (), {"content": type("Cont", (), {"parts": parts})()})()
        return type("Chunk", (), {"candidates": [cand], "usage_metadata": None})()

    class _FakeThoughtsModels:
        async def generate_content_stream(self, model=None, config=None, contents=None):
            captured_configs.append((model, config))

            async def _gen():
                yield _chunk(thought="Крок 1: визначаю формат. ")
                yield _chunk(thought="Крок 2: формую відповідь.")
                yield _chunk(text="Фінальний текст")

            return _gen()

    gemini_svc.client = type("C", (), {"aio": type("A", (), {"models": _FakeThoughtsModels()})()})()
    gemini_svc.MODEL_CHAIN = ["gemini-3.8-flash"]

    try:
        reply = await gemini_svc.ask_ai("Поясни ентропію", [], None, None, user_id="u-th", brain_mode="universal")
        assert reply == "Фінальний текст"
        assert len(captured_configs) == 1
        cfg = captured_configs[0][1]
        assert cfg.thinking_config is not None
        assert cfg.thinking_config.include_thoughts is True
        assert get_monitor().last_thoughts == "Крок 1: визначаю формат. Крок 2: формую відповідь."
    finally:
        gemini_svc.client = saved_client
        gemini_svc.MODEL_CHAIN = saved_chain


def test_chat_job_lifecycle_status_cancel_and_result(tmp_path):
    """Життєвий цикл job_id: статус active_job у процесі, GET /api/chat/jobs/{id}, скасування і результат."""
    from fastapi.testclient import TestClient
    import main
    import api.dependencies as auth_deps
    import services.gemini as gemini_svc

    saved_client = gemini_svc.client
    saved_chain = list(gemini_svc.MODEL_CHAIN)
    main.app.dependency_overrides[auth_deps.current_user_id] = lambda: "u-job-test"

    class _SlowThenOkModels:
        async def generate_content_stream(self, model=None, config=None, contents=None):
            async def _gen():
                parts_th = [type("P", (), {"text": "Думаю над картками...", "thought": True})()]
                yield type("Chunk", (), {
                    "candidates": [type("Cand", (), {"content": type("Cont", (), {"parts": parts_th})()})()],
                    "usage_metadata": None,
                })()
                await asyncio.sleep(0.05)
                parts_txt = [type("P", (), {"text": "Ось готова відповідь", "thought": False})()]
                yield type("Chunk", (), {
                    "candidates": [type("Cand", (), {"content": type("Cont", (), {"parts": parts_txt})()})()],
                    "usage_metadata": None,
                })()

            return _gen()

    gemini_svc.client = type("C", (), {"aio": type("A", (), {"models": _SlowThenOkModels()})()})()
    gemini_svc.MODEL_CHAIN = ["gemini-3.8-flash"]

    try:
        with TestClient(main.app) as c:
            res = c.post(
                "/api/chat",
                data={"message": "Тест job", "history": "[]", "chat_id": "chat-1", "job_id": "job-test-1"},
            )
            assert res.status_code == 200
            body = res.json()
            assert body["job_id"] == "job-test-1"
            assert body["thoughts"] == "Думаю над картками..."

            job_res = c.get("/api/chat/jobs/job-test-1")
            assert job_res.status_code == 200
            job_data = job_res.json()
            assert job_data["status"] == "completed"
            assert job_data["chat_id"] == "chat-1"
            assert job_data["result"]["reply"] == "Ось готова відповідь"

            # Перевірка скасування на idle / active
            cancel_res = c.post("/api/chat/cancel")
            assert cancel_res.status_code == 200
    finally:
        main.app.dependency_overrides.pop(auth_deps.current_user_id, None)
        gemini_svc.client = saved_client
        gemini_svc.MODEL_CHAIN = saved_chain



def test_custom_user_model_chain_priority_and_reset():
    """Кастомний порядок моделей через API має пріоритет у ask_ai, а скидання повертає авто-роутинг."""
    from fastapi.testclient import TestClient
    import main
    import api.dependencies as auth_deps
    import db as database
    import services.gemini as gemini_svc

    test_uid = "u-custom-chain-e2e"
    saved_client = gemini_svc.client
    called_models: list[str] = []

    class _RecordingModels:
        async def generate_content_stream(self, model=None, config=None, contents=None):
            called_models.append(model)
            if model == "gemini-4-hydrogen":
                raise RuntimeError("503 overloaded")

            async def _gen():
                yield type("Chunk", (), {"text": "Відповідь за порядком користувача", "candidates": [], "usage_metadata": None})()

            return _gen()

    gemini_svc.client = type("C", (), {"aio": type("A", (), {"models": _RecordingModels()})()})()
    main.app.dependency_overrides[auth_deps.current_user_id] = lambda: test_uid

    try:
        with TestClient(main.app) as c:
            payload = [
                {"name": "gemini-4-hydrogen", "enabled": True},
                {"name": "gemini-3.6-flash", "enabled": True},
                {"name": "gemini-3.1-flash-lite", "enabled": False},
                {"name": "gemini-3.5-flash-lite", "enabled": True},
                {"name": "gemini-3.8-flash", "enabled": True},
            ]
            put_res = c.put("/api/system/model-chain", json={"models": payload})
            assert put_res.status_code == 200
            assert put_res.json()["is_custom"] is True

        called_models.clear()
        reply = asyncio.run(gemini_svc.ask_ai("Привіт", [], None, None, user_id=test_uid, brain_mode="universal"))
        assert reply == "Відповідь за порядком користувача"
        assert called_models == ["gemini-4-hydrogen", "gemini-3.6-flash"]

        with TestClient(main.app) as c:
            del_res = c.delete("/api/system/model-chain")
            assert del_res.status_code == 200
            assert del_res.json()["is_custom"] is False

        called_models.clear()
        reply2 = asyncio.run(gemini_svc.ask_ai("Привіт знову", [], None, None, user_id=test_uid, brain_mode="universal"))
        assert reply2 == "Відповідь за порядком користувача"
        # Після скидання universal повертається до Smart-пресету: gemini-4-hydrogen (503 у моку) -> наступна Smart
        assert called_models[0] == "gemini-4-hydrogen"
        assert len(called_models) == 2
    finally:
        main.app.dependency_overrides.pop(auth_deps.current_user_id, None)
        gemini_svc.client = saved_client
        try:
            asyncio.run(database.delete_user_model_chain(test_uid))
            asyncio.run(database.close_pool())
        except Exception:
            pass



@pytest.mark.asyncio
async def test_redesign_style_with_image_prompt_and_preserves_fields(tmp_path, monkeypatch: pytest.MonkeyPatch):
    """redesign_style генерує чистий CSS, зберігає {{Field}} і підставляє фонове фото, коли ENABLE_AI_IMAGE_GEN=True."""
    import services.style_editor as style_editor
    import services.style_media as style_media

    orig_media_dir = style_media.STYLE_MEDIA_DIR
    orig_gen = style_editor.generate_style_background_image
    style_media.STYLE_MEDIA_DIR = str(tmp_path)
    monkeypatch.setattr(style_editor, "ENABLE_AI_IMAGE_GEN", True)

    async def _fake_gen(prompt: str):
        assert "sakura" in prompt.lower()
        img_file = tmp_path / "style-bg-test123.png"
        img_file.write_bytes(b"\x89PNG\r\n\x1a\nfakepng")
        return "style-bg-test123.png", "/api/style-media/style-bg-test123.png"

    style_editor.generate_style_background_image = _fake_gen

    async def _fake_ask(**kwargs):
        return json.dumps({
            "action": "redesign_style",
            "reply": "Повністю оновлено стиль у японській естетиці сакури.",
            "image_prompt": "Japanese sakura blossoms and pagoda at dusk, deep rose aesthetic",
            "css_patches": [],
            "qfmt_patches": [],
            "afmt_patches": [],
            "full_style": {
                "name": "Sakura Night",
                "css": (
                    "body, .card {\n"
                    "  background-image: linear-gradient(rgba(16,12,22,0.58), rgba(16,12,22,0.74)), url(\"{{BG_IMAGE_URL}}\");\n"
                    "  background-size: cover;\n"
                    "  background-position: center;\n"
                    "  color: #fce7f3;\n"
                    "}\n"
                    ".card-content { position: relative; z-index: 1; }"
                ),
                "qfmt": "<div class='card-content'>{{Питання}}</div>",
                "afmt": "<div class='card-content'>{{FrontSide}}<hr id='answer'>{{Відповідь}}</div>",
            },
        }, ensure_ascii=False)

    try:
        res = await style_editor.run_style_brain(
            message="Перероби стиль повністю в японському стилі з сакурою і пагодою",
            style_obj={
                "id": "st-redesign",
                "name": "Old Style",
                "css": ".card::before { width: 35%; }",
                "fields": ["Питання", "Відповідь"],
                "qfmt": "{{Питання}}",
                "afmt": "{{FrontSide}}<hr id='answer'>{{Відповідь}}",
            },
            ask_fn=_fake_ask,
            user_id="u-redesign",
        )
        prop = res["style_proposal"]
        assert prop is not None
        assert prop["action"] == "redesign_style"
        assert "/api/style-media/style-bg-test123.png" in prop["proposed_css"]
        assert "width: 35%" not in prop["proposed_css"]
        assert "{{Питання}}" in prop["proposed_qfmt"]
        assert "{{Відповідь}}" in prop["proposed_afmt"]
    finally:
        style_editor.generate_style_background_image = orig_gen
        style_media.STYLE_MEDIA_DIR = orig_media_dir


@pytest.mark.asyncio
async def test_style_html_shells_db_roundtrip_and_rollback() -> None:
    """Стиль із front_html/back_html (<svg class='jp-bg-svg'> + {{CONTENT}}) зберігається в БД і відкатується через style_versions."""
    pool = await database.get_pool()
    user_id = await pool.fetchval("SELECT id::text FROM auth.users LIMIT 1")
    if not user_id:
        pytest.skip("No auth.users in DB")

    style_id = str(uuid.uuid4())
    front_v1 = '<svg class="jp-bg-svg" viewBox="0 0 1200 800"><circle cx="600" cy="400" r="100"/></svg><div class="card-container">{{CONTENT}}</div>'
    back_v1 = '<svg class="jp-bg-svg" viewBox="0 0 1200 800"><circle cx="600" cy="400" r="100"/></svg><div class="card-container">{{CONTENT}}</div>'
    css_v1 = ".jp-bg-svg { position: fixed; inset: 0; } .card-container { position: relative; z-index: 2; }"

    front_v2 = '<svg class="jp-bg-svg" viewBox="0 0 1200 800"><rect width="1200" height="800"/></svg><div class="card-container">{{CONTENT}}</div>'
    css_v2 = css_v1 + "\n.card-container { padding: 40px; }"

    try:
        created = await database.create_style(
            user_id=user_id,
            style_id=style_id,
            name=f"Minka Test {style_id[:8]}",
            css=css_v1,
            front_html=front_v1,
            back_html=back_v1,
        )
        assert created is not None
        assert created["frontHtml"] == front_v1
        assert created["backHtml"] == back_v1

        applied = await database.apply_style_proposal(
            user_id=user_id,
            style_id=style_id,
            new_css=css_v2,
            summary="Оновлення SVG",
            front_html=front_v2,
            back_html=back_v1,
        )
        assert applied is not None
        assert applied["style"]["frontHtml"] == front_v2
        assert applied["style"]["css"] == css_v2

        rolled = await database.rollback_style(user_id=user_id, style_id=style_id)
        assert rolled is not None
        assert rolled["style"]["frontHtml"] == front_v1
        assert rolled["style"]["backHtml"] == back_v1
        assert rolled["style"]["css"] == css_v1
    finally:
        await database.delete_style(user_id, style_id)
        await database.close_pool()


def test_style_editor_rejects_ghost_svg_classes_missing_from_html() -> None:
    """run_style_brain відхиляє redesign, якщо CSS містить .jp-bg-svg, а front_html/back_html його не мають."""
    import services.style_editor as style_editor

    async def _fake_ask(**kwargs):
        return json.dumps({
            "action": "redesign_style",
            "reply": "Оновив стиль",
            "full_style": {
                "name": "Ghost SVG",
                "css": ".jp-bg-svg { position: fixed; inset: 0; } .card-container { z-index: 2; }",
                "front_html": "<div class='card-container'>{{CONTENT}}</div>",
                "back_html": "<div class='card-container'>{{CONTENT}}</div>",
            },
        }, ensure_ascii=False)

    res = asyncio.run(style_editor.run_style_brain(
        message="додай Фудзі SVG",
        style_obj={"id": "s1", "name": "Test", "css": "", "front_html": "{{CONTENT}}", "back_html": "{{CONTENT}}"},
        ask_fn=_fake_ask,
    ))
    assert res["style_proposal"] is None
    assert "jp-bg-svg" in res["reply"]


def test_style_prompt_forbids_manual_svg_landscapes_and_duplicate_back_badge() -> None:
    """STYLE_SYSTEM_PROMPT не вимагає image_prompt, забороняє примітивні SVG-пейзажі та дублювання бейджа 'Відповідь'."""
    import services.style_editor as style_editor

    prompt = style_editor.STYLE_SYSTEM_PROMPT
    assert style_editor.ENABLE_AI_IMAGE_GEN is False
    assert "НЕ використовуй" in prompt and "image_prompt" in prompt
    assert "/api/style-media/" in prompt
    assert "ЗАБОРОНЕНО малювати складні пейзажі" in prompt
    assert "ЗАБОРОНЕНО дублювати назву поля у `back_html`" in prompt


def test_style_editor_logs_warning_when_image_generation_fails(monkeypatch: pytest.MonkeyPatch) -> None:
    """Якщо ENABLE_AI_IMAGE_GEN=True і generate_style_background_image повертає None, style_editor явно попереджає."""
    import services.style_editor as style_editor
    from services.process_monitor import get_monitor

    async def _failing_gen(prompt: str):
        get_monitor().log_event("Image API (gemini-3.1-flash-image-preview): 429 RESOURCE_EXHAUSTED", level="warning")
        return None

    monkeypatch.setattr(style_editor, "ENABLE_AI_IMAGE_GEN", True)
    monkeypatch.setattr(style_editor, "generate_style_background_image", _failing_gen)

    async def _fake_ask(**kwargs):
        return json.dumps({
            "action": "redesign_style",
            "reply": "Оновив стиль із фоновою ілюстрацією.",
            "image_prompt": "Japanese minka house at sunset with sakura",
            "full_style": {
                "name": "Minka Sunset",
                "css": '.card { background-image: url("{{BG_IMAGE_URL}}"); background-size: cover; } .card-container { z-index: 2; }',
                "front_html": '<div class="card-container">{{CONTENT}}</div>',
                "back_html": '<div class="card-container">{{CONTENT}}</div>',
            },
        }, ensure_ascii=False)

    res = asyncio.run(style_editor.run_style_brain(
        message="Зроби японський стиль із сакурою на заході сонця",
        style_obj={"id": "s2", "name": "Old", "css": "", "front_html": "{{CONTENT}}", "back_html": "{{CONTENT}}"},
        ask_fn=_fake_ask,
    ))
    prop = res["style_proposal"]
    assert prop is not None
    assert "{{BG_IMAGE_URL}}" not in prop["proposed_css"]
    assert any("Image API" in item for item in prop["diff_summary"])
    assert "Image API" in res["reply"]
    events = get_monitor().events
    assert any("RESOURCE_EXHAUSTED" in e["text"] for e in events)


def test_gemma4_skips_thinking_config_and_fallbacks_on_400_or_large_context() -> None:
    """Gemma 4 не отримує ThinkingConfig, пропускається при файлі або >10K токенів, і 400 на Gemma не обриває ланцюг."""
    saved_client = gemini_svc.client
    recorded_configs: list[tuple[str, object, object]] = []

    class _FakeModels:
        async def generate_content_stream(self, model=None, config=None, contents=None):
            recorded_configs.append((model, config, contents))
            if model == "gemma-4-26b-a4b-it":
                raise RuntimeError("400 INVALID_ARGUMENT: incompatible feature")

            async def _gen():
                yield type("Chunk", (), {"text": "OK від fallback", "candidates": [], "usage_metadata": None})()

            return _gen()

    gemini_svc.client = type("C", (), {"aio": type("A", (), {"models": _FakeModels()})()})()
    try:
        # 1) 400 на Gemma 4 не зупиняє ланцюг і передає запит далі, без thinking_config/system_instruction
        res1 = asyncio.run(
            gemini_svc.ask_ai(
                "Коротке питання",
                [],
                None,
                None,
                user_chain=[
                    {"name": "gemma-4-26b-a4b-it", "enabled": True},
                    {"name": "gemini-3.1-flash-lite", "enabled": True},
                ],
            )
        )
        assert res1 == "OK від fallback"
        gemma_calls = [c for c in recorded_configs if c[0] == "gemma-4-26b-a4b-it"]
        assert len(gemma_calls) == 1
        gemma_cfg = gemma_calls[0][1]
        assert getattr(gemma_cfg, "thinking_config", None) is None
        assert getattr(gemma_cfg, "system_instruction", None) is None
        assert getattr(gemma_cfg, "response_mime_type", None) is None

        # 2) При прикріпленому файлі Gemma 4 пропускається одразу без виклику
        recorded_configs.clear()
        res2 = asyncio.run(
            gemini_svc.ask_ai(
                "Опрацюй файл",
                [],
                b"%PDF-1.4",
                "application/pdf",
                user_chain=[
                    {"name": "gemma-4-26b-a4b-it", "enabled": True},
                    {"name": "gemini-3.1-flash-lite", "enabled": True},
                ],
            )
        )
        assert res2 == "OK від fallback"
        assert [c[0] for c in recorded_configs] == ["gemini-3.1-flash-lite"]

        # 3) При запиті >10K токенів (>30K символів) Gemma 4 пропускається одразу
        recorded_configs.clear()
        res3 = asyncio.run(
            gemini_svc.ask_ai(
                "А" * 35000,
                [],
                None,
                None,
                user_chain=[
                    {"name": "gemma-4-31b-it", "enabled": True},
                    {"name": "gemini-3.1-flash-lite", "enabled": True},
                ],
            )
        )
        assert res3 == "OK від fallback"
        assert [c[0] for c in recorded_configs] == ["gemini-3.1-flash-lite"]
    finally:
        gemini_svc.client = saved_client


def test_legacy_user_model_chain_migrates_removed_and_appends_new_models() -> None:
    """Старий збережений user_model_chains очищується від застарілих моделей і зберігає обрану кількість (а з append_missing=True дописує нові)."""
    legacy_saved = [
        {"name": "gemini-4-hydrogen", "enabled": True},
        {"name": "gemini-2.5-flash-lite", "enabled": True},
        {"name": "gemini-flash-lite-latest", "enabled": True},
        {"name": "gemini-3.6-flash", "enabled": False},
    ]
    # За замовчуванням не дописує зайвих моделей — поважає кількість, обрану користувачем
    normalized = gemini_svc.normalize_user_chain_entries(legacy_saved)
    names = [m["name"] for m in normalized]

    assert "gemini-2.5-flash-lite" not in names
    assert "gemini-flash-lite-latest" not in names
    assert names == ["gemini-4-hydrogen", "gemini-3.6-flash"]
    assert normalized[1]["enabled"] is False

    # З append_missing=True доповнює відсутні моделі в кінець
    normalized_full = gemini_svc.normalize_user_chain_entries(legacy_saved, append_missing=True)
    full_names = [m["name"] for m in normalized_full]
    for expected_new in ("gemini-3-flash-preview", "gemini-robotics-er-2-preview", "gemma-4-26b-a4b-it", "gemma-4-31b-it"):
        assert expected_new in full_names
        assert full_names.index(expected_new) > full_names.index("gemini-3.6-flash")


def test_style_editor_skips_ai_image_gen_and_preserves_uploaded_style_media(monkeypatch: pytest.MonkeyPatch) -> None:
    """За замовчуванням AI-генерація фону вимкнена, а існуючий /api/style-media/... у CSS зберігається при патчі."""
    import services.style_editor as style_editor

    called = False

    async def _should_not_run(prompt: str):
        nonlocal called
        called = True
        return "x.png", "/api/style-media/x.png"

    monkeypatch.setattr(style_editor, "generate_style_background_image", _should_not_run)

    orig_css = (
        ".card { color: #ffffff; }\n"
        '/* STYLE_BG_START */\nbody, .card { background-image: url("/api/style-media/user-bg-1.png"); }\n/* STYLE_BG_END */'
    )

    async def _fake_ask(**kwargs):
        return json.dumps({
            "action": "patch_style",
            "reply": "Збільшив шрифт тексту.",
            "css_patches": [{"search": "color: #ffffff;", "replace": "color: #ffe4e6; font-size: 22px;"}],
        }, ensure_ascii=False)

    res = asyncio.run(style_editor.run_style_brain(
        message="збільш шрифт",
        style_obj={"id": "s-keep", "name": "Keep BG", "css": orig_css, "front_html": "{{CONTENT}}", "back_html": "{{CONTENT}}"},
        ask_fn=_fake_ask,
    ))
    assert called is False
    prop = res["style_proposal"]
    assert prop is not None
    assert "/api/style-media/user-bg-1.png" in prop["proposed_css"]
    assert "font-size: 22px;" in prop["proposed_css"]


def test_upload_and_delete_style_background_endpoint(tmp_path) -> None:
    """POST і DELETE /api/styles/{id}/background зберігають/видаляють локальний фон у data/style_media та версіюють стиль."""
    import services.style_media as style_media

    async def _setup() -> tuple[str | None, str]:
        pool = await database.get_pool()
        uid = await pool.fetchval("SELECT id::text FROM auth.users LIMIT 1")
        sid = str(uuid.uuid4())
        if uid:
            created = await database.create_style(
                user_id=uid,
                style_id=sid,
                name=f"BG Upload {sid[:8]}",
                css=".card { color: #ffffff; }",
            )
            assert created is not None
        await database.close_pool()
        return uid, sid

    async def _cleanup(uid: str, sid: str) -> None:
        await database.delete_style(uid, sid)
        await database.close_pool()

    user_id, style_id = asyncio.run(_setup())
    if not user_id:
        pytest.skip("No auth.users in DB")

    orig_dir = style_media.STYLE_MEDIA_DIR
    style_media.STYLE_MEDIA_DIR = str(tmp_path)
    app.dependency_overrides[auth_deps.current_user_id] = lambda: user_id

    try:
        with TestClient(app) as c:
            up_res = c.post(
                f"/api/styles/{style_id}/background",
                files={"file": ("bg.png", b"\x89PNG\r\n\x1a\nfake-bg-bytes", "image/png")},
            )
            assert up_res.status_code == 200, up_res.text
            data = up_res.json()
            assert data["url"].startswith("/api/style-media/style-bg-")
            assert data["url"] in data["style"]["css"]
            assert data.get("version_id")

            fname = data["url"].split("/")[-1]
            assert (tmp_path / fname).is_file()

            del_res = c.delete(f"/api/styles/{style_id}/background")
            assert del_res.status_code == 200, del_res.text
            del_data = del_res.json()
            assert "/api/style-media/" not in del_data["style"]["css"]
            assert ".card { color: #ffffff; }" in del_data["style"]["css"]
    finally:
        style_media.STYLE_MEDIA_DIR = orig_dir
        app.dependency_overrides.pop(auth_deps.current_user_id, None)
        asyncio.run(_cleanup(user_id, style_id))


def test_universal_mode_sets_65536_max_output_tokens_and_logs_max_tokens_finish_reason() -> None:
    """Режим universal ставить max_output_tokens=65536 і фіксує finish_reason=MAX_TOKENS у ProcessMonitor."""
    saved_client = gemini_svc.client
    captured: dict[str, object] = {}

    class _FakeModels:
        async def generate_content_stream(self, model=None, config=None, contents=None):
            captured["model"] = model
            captured["config"] = config

            async def _gen():
                cand = type(
                    "Cand",
                    (),
                    {
                        "content": type("Cont", (), {"parts": [type("P", (), {"text": '{"cards": []}', "thought": False})()]})(),
                        "finish_reason": "MAX_TOKENS",
                    },
                )()
                yield type("Chunk", (), {"candidates": [cand], "usage_metadata": None})()

            return _gen()

    gemini_svc.client = type("C", (), {"aio": type("A", (), {"models": _FakeModels()})()})()
    try:
        from services.process_monitor import get_monitor

        asyncio.run(gemini_svc.ask_ai("Зроби 120 карток", [], None, None, brain_mode="universal"))
        assert captured["config"].max_output_tokens == 65536
        mon = get_monitor()
        assert mon.last_finish_reason == "MAX_TOKENS"
        assert any("MAX_TOKENS" in ev["text"] for ev in mon.events)
    finally:
        gemini_svc.client = saved_client


def test_chunked_cards_continuation_collects_full_120_without_duplicates() -> None:
    """При MAX_TOKENS або менше карток, ніж замовлено (70 із 120), дозапит добирає всі 120 без дублів і на high-RPD ланцюгу."""
    from services.chunked_cards import generate_cards_with_chunking_and_continuation

    mon = ProcessMonitor(gemini_svc.MODEL_CHAIN)
    calls: list[dict[str, object]] = []

    def _make_cards_json(start: int, end: int) -> str:
        cards = [
            {"fields": {"Термін": f"Термін {i}", "Визначення": f"Опис {i}"}}
            for i in range(start, end + 1)
        ]
        return json.dumps(
            {
                "deck_name": "Екзамен 120",
                "model": {"name": "ExamDeck", "fields": ["Термін", "Визначення"], "css": "", "templates": []},
                "cards": cards,
            },
            ensure_ascii=False,
        )

    async def _fake_ask(**kwargs):
        calls.append(kwargs)
        pass_num = len(calls)
        if pass_num == 1:
            mon.last_finish_reason = "MAX_TOKENS"
            return _make_cards_json(1, 70)
        mon.last_finish_reason = "STOP"
        # Навмисно включаємо 5 дублів (66..70) + нові 71..120
        return _make_cards_json(66, 120)

    res_json = asyncio.run(
        generate_cards_with_chunking_and_continuation(
            message="Зроби 120 карток з файлу",
            history_list=[],
            file_bytes=None,
            mime_type=None,
            style_name="",
            style_css="",
            user_id="u-cont",
            last_cards=None,
            ask_fn=_fake_ask,
            monitor=mon,
        )
    )
    parsed = json.loads(res_json)
    assert len(parsed["cards"]) == 120
    terms = [c["fields"]["Термін"] for c in parsed["cards"]]
    assert len(set(terms)) == 120
    assert terms[0] == "Термін 1"
    assert terms[-1] == "Термін 120"
    assert len(calls) == 2
    # High-RPD chain: жодної 20/день моделі чи Gemma 4
    chain_names = [m["name"] for m in calls[0]["user_chain"]]
    assert all("flash-lite" in n and not n.startswith("gemma-") for n in chain_names)


def test_split_large_180kb_text_respects_paragraph_boundaries_and_cancels_between_chunks() -> None:
    """180 КБ тексту ріжеться по межах абзаців без розриву речень, і cancel_event зупиняє між чанками."""
    from services.chunked_cards import (
        generate_cards_with_chunking_and_continuation,
        split_text_into_chunks,
    )

    para = "Термін: Означення терміна. Друге речення абзацу для перевірки цілісності.\n\n"
    large_text = para * 2600  # ~185 KB
    assert len(large_text.encode("utf-8")) > 180 * 1024

    chunks = split_text_into_chunks(large_text, max_chars=38_000)
    assert len(chunks) >= 4
    for ch in chunks:
        assert len(ch) <= 38_000
        assert ch.endswith("цілісності.")

    mon = ProcessMonitor(gemini_svc.MODEL_CHAIN)
    cancel_ev = asyncio.Event()
    chunk_calls = 0

    async def _fake_ask(**kwargs):
        nonlocal chunk_calls
        chunk_calls += 1
        if chunk_calls == 1:
            cancel_ev.set()
        return json.dumps(
            {
                "deck_name": "Велика колода",
                "model": {"name": "Big", "fields": ["Питання", "Відповідь"], "css": "", "templates": []},
                "cards": [{"fields": {"Питання": f"Q{chunk_calls}", "Відповідь": f"A{chunk_calls}"}}],
            }
        )

    with pytest.raises(asyncio.CancelledError):
        asyncio.run(
            generate_cards_with_chunking_and_continuation(
                message="Створи картки з усього файлу",
                history_list=[],
                file_bytes=large_text.encode("utf-8"),
                mime_type="text/plain",
                style_name="",
                style_css="",
                user_id="u-cancel-chunk",
                last_cards=None,
                ask_fn=_fake_ask,
                monitor=mon,
                cancel_event=cancel_ev,
            )
        )
    assert chunk_calls == 1


def test_process_monitor_per_user_finish_reason_isolation() -> None:
    """Concurrent users do not overwrite each other's finish_reason or thoughts."""
    mon = ProcessMonitor(gemini_svc.MODEL_CHAIN)
    mon.set_user_finish_reason("user-a", "MAX_TOKENS")
    mon.set_user_thoughts("user-a", "A thoughts")
    mon.set_user_finish_reason("user-b", "STOP")
    mon.set_user_thoughts("user-b", "B thoughts")

    assert mon.get_user_finish_reason("user-a") == "MAX_TOKENS"
    assert mon.get_user_finish_reason("user-b") == "STOP"
    assert mon.get_user_thoughts("user-a") == "A thoughts"
    assert mon.get_user_thoughts("user-b") == "B thoughts"


def test_chunked_cards_large_text_skips_global_continuation_loop() -> None:
    """Large text files must NOT run the sourceless global continuation loop after chunk passes."""
    from services.chunked_cards import generate_cards_with_chunking_and_continuation

    para = "Термін: Означення терміна. Пояснення достатньої довжини для великого файлу.\n\n"
    large_text = para * 600  # > 30 KB
    assert len(large_text.encode("utf-8")) > 30 * 1024

    mon = ProcessMonitor(gemini_svc.MODEL_CHAIN)
    prompts_seen: list[str] = []

    async def _fake_ask(**kwargs):
        prompts_seen.append(kwargs["prompt_text"])
        return json.dumps(
            {
                "deck_name": "Велика колода",
                "model": {"name": "Big", "fields": ["Питання", "Відповідь"], "css": "", "templates": []},
                "cards": [{"fields": {"Питання": f"Q{len(prompts_seen)}", "Відповідь": "A"}}],
            }
        )

    res = asyncio.run(
        generate_cards_with_chunking_and_continuation(
            message="Зроби 100 карток",
            history_list=[],
            file_bytes=large_text.encode("utf-8"),
            mime_type="text/plain",
            style_name="",
            style_css="",
            user_id="u-large-no-global",
            last_cards=None,
            ask_fn=_fake_ask,
            monitor=mon,
        )
    )
    parsed = json.loads(res)
    assert len(parsed["cards"]) >= 1
    assert all("Початковий запит:" not in p for p in prompts_seen)


def test_deck_editor_honours_monitor_is_user_cancelled() -> None:
    """run_deck_brain checks monitor.is_user_cancelled(user_id) between batches."""
    mon = ProcessMonitor(gemini_svc.MODEL_CHAIN)
    job = mon.create_job("u-deck-cancel", "c1", "deck", "edit")
    mon.cancel_job("u-deck-cancel", job["job_id"])

    calls = 0

    async def _fake_ask(**kwargs):
        nonlocal calls
        calls += 1
        return "{}"

    deck_obj = {
        "id": "deck-1",
        "title": "Test",
        "fieldNames": ["Питання", "Відповідь"],
        "cards": [{"id": "c-1", "values": {"Питання": "Q", "Відповідь": "A"}}],
    }

    with pytest.raises(asyncio.CancelledError):
        asyncio.run(
            run_deck_brain(
                message="Онови картки",
                deck_obj=deck_obj,
                ask_fn=_fake_ask,
                monitor=mon,
                user_id="u-deck-cancel",
            )
        )
    assert calls == 0


def test_custom_user_chain_preserved_for_large_text_and_import_mode() -> None:
    """Кастомний user_chain користувача має зберігатись навіть для великого файлу (>30 КБ) та в import-режимі."""
    from services.card_import_mode import run_import_mode
    from services.chunked_cards import generate_cards_with_chunking_and_continuation

    custom_chain = [
        {"name": "gemini-3.5-flash-lite", "enabled": True},
        {"name": "gemini-3.6-flash", "enabled": True},
        {"name": "gemini-3.1-flash-lite", "enabled": False},
    ]

    para = "Термін: Означення терміна для перевірки збереження кастомного ланцюга моделей.\n\n"
    large_text = para * 600  # > 30 KB
    assert len(large_text.encode("utf-8")) > 30 * 1024

    mon = ProcessMonitor(gemini_svc.MODEL_CHAIN)
    seen_chains: list[object] = []

    async def _fake_ask(**kwargs):
        seen_chains.append(kwargs.get("user_chain"))
        return json.dumps(
            {
                "deck_name": "Кастомна колода",
                "model": {"name": "Custom", "fields": ["Питання", "Відповідь"], "css": "", "templates": []},
                "cards": [{"fields": {"Питання": f"Q{len(seen_chains)}", "Відповідь": "A"}}],
            }
        )

    asyncio.run(
        generate_cards_with_chunking_and_continuation(
            message="Проаналізуй файл і зроби картки",
            history_list=[],
            file_bytes=large_text.encode("utf-8"),
            mime_type="text/plain",
            style_name="",
            style_css="",
            user_id="u-custom-chunk",
            last_cards=None,
            ask_fn=_fake_ask,
            monitor=mon,
            user_chain=custom_chain,
        )
    )
    assert len(seen_chains) >= 1
    assert seen_chains[0] == custom_chain

    seen_import_chains: list[object] = []

    async def _fake_import_ask(**kwargs):
        seen_import_chains.append(kwargs.get("user_chain"))
        return json.dumps(
            {
                "deck_name": "Імпорт",
                "model": {"name": "Imp", "fields": ["Питання", "Відповідь"], "css": "", "templates": []},
                "cards": [{"fields": {"Питання": "Q1", "Відповідь": "A1"}}],
            }
        )

    asyncio.run(
        run_import_mode(
            message="Перенеси картки",
            file_bytes=("Нестандартний запис без розділювачів.\n" * 10).encode("utf-8"),
            filename="notes.txt",
            mime_type="text/plain",
            style_obj=None,
            style_name="",
            style_css="",
            user_id="u-custom-import",
            ask_fn=_fake_import_ask,
            monitor=mon,
            user_chain=custom_chain,
        )
    )
    assert len(seen_import_chains) >= 1
    assert seen_import_chains[0] == custom_chain


def test_process_monitor_clears_active_state_and_elapsed_on_cancel_and_fail() -> None:
    """Після cancel_generation та end_generation(success=False) жодна модель не лишається active з elapsed_ms > 0."""
    import contextlib
    import time

    async def _run() -> None:
        mon = ProcessMonitor(gemini_svc.MODEL_CHAIN)
        dummy_task = asyncio.create_task(asyncio.sleep(10))
        mon.init_model_run(["gemini-3.5-flash-lite", "gemini-3.1-flash-lite"], brain_mode="universal")
        mon.start_generation("u-timer", "тест", dummy_task)
        mon.mark_model_active("gemini-3.5-flash-lite")

        entry = mon._find_model_status("gemini-3.5-flash-lite")
        assert entry is not None
        entry["started_at"] = int(time.time() * 1000) - 15_000

        running_status = mon.get_status("u-timer")
        assert running_status["is_generating"] is True
        active_entry = next(m for m in running_status["model_statuses"] if m["name"] == "gemini-3.5-flash-lite")
        assert active_entry["state"] == "active"
        assert active_entry["elapsed_ms"] >= 14_000

        mon.cancel_generation("u-timer")
        with contextlib.suppress(asyncio.CancelledError):
            await dummy_task

        after_cancel = mon.get_status("u-timer")
        assert after_cancel["is_generating"] is False
        assert all(m["state"] != "active" for m in after_cancel["model_statuses"])
        assert all(m["elapsed_ms"] == 0 for m in after_cancel["model_statuses"])

        # Перевірка end_generation(success=False)
        fail_task = asyncio.create_task(asyncio.sleep(0))
        await fail_task
        mon.init_model_run(["gemini-3.5-flash-lite", "gemini-3.1-flash-lite"], brain_mode="universal")
        mon.start_generation("u-timer", "тест 2", fail_task)
        mon.mark_model_active("gemini-3.5-flash-lite")
        entry2 = mon._find_model_status("gemini-3.5-flash-lite")
        assert entry2 is not None
        entry2["started_at"] = int(time.time() * 1000) - 8_000

        mon.end_generation("u-timer", fail_task, success=False)
        after_fail = mon.get_status("u-timer")
        assert after_fail["is_generating"] is False
        assert all(m["state"] != "active" for m in after_fail["model_statuses"])
        assert all(m["elapsed_ms"] == 0 for m in after_fail["model_statuses"])

    asyncio.run(_run())


def test_find_dead_question_field_name_selectors_detects_question_descendants() -> None:
    """Детектор знаходить мертві селектори `.anki-field-name`/`.label` для 1-го поля й не чіпає валідні."""
    from services.style_editor import find_dead_question_field_name_selectors

    css = """
    /* [data-field*="Питання"] .anki-field-name { color: red; } */
    [data-field*="Питання"] .anki-field-name { background: pink; }
    .anki-question .anki-field-name { color: #fff; }
    .anki-field-1 > .label { font-size: 12px; }
    [data-field="Відповідь"] .anki-field-name { background: crimson; }
    .anki-field-name { text-transform: uppercase; }
    .anki-question::before { content: "🌸"; display: flex; }
    """
    dead = find_dead_question_field_name_selectors(css, first_field="Питання")
    assert dead == [
        '[data-field*="Питання"] .anki-field-name',
        ".anki-question .anki-field-name",
        ".anki-field-1 > .label",
    ]


def test_style_editor_retries_when_patch_targets_dead_question_field_name() -> None:
    """Якщо патч чіпає `[data-field*="Питання"] .anki-field-name`, run_style_brain робить retry з підказкою."""
    import services.style_editor as style_editor

    orig_css = (
        ".card { color: #fff; }\n"
        '[data-field*="Питання"] .anki-field-name {\n'
        '  content: "🏮";\n'
        "  background: #333;\n"
        "}\n"
        '[data-field="Відповідь"] .anki-field-name {\n'
        "  background: #b91c1c;\n"
        "}\n"
    )
    prompts_seen: list[str] = []

    async def _fake_ask(**kwargs):
        prompts_seen.append(kwargs["prompt_text"])
        if len(prompts_seen) == 1:
            return json.dumps({
                "action": "patch_style",
                "reply": "Оновив бейдж сакурою",
                "css_patches": [{
                    "search": '[data-field*="Питання"] .anki-field-name {\n  content: "🏮";\n  background: #333;\n}',
                    "replace": '[data-field*="Питання"] .anki-field-name {\n  content: "🌸";\n  background: #fbcfe8;\n}',
                }],
            }, ensure_ascii=False)
        return json.dumps({
            "action": "patch_style",
            "reply": "Додав квіточку сакури над питанням через .anki-question::before",
            "css_patches": [{
                "search": '[data-field*="Питання"] .anki-field-name {\n  content: "🏮";\n  background: #333;\n}',
                "replace": '.anki-question::before {\n  content: "🌸";\n  display: flex;\n  margin: 0 auto 12px;\n  background: #fbcfe8;\n}',
            }],
        }, ensure_ascii=False)

    res = asyncio.run(style_editor.run_style_brain(
        message="додай сакуру 🌸 з рожевим фоном зверху поля питання",
        style_obj={
            "id": "twilight-sakura",
            "name": "Twilight Sakura Glass",
            "fields": ["Питання", "Відповідь"],
            "css": orig_css,
            "front_html": '<div class="card-container">{{CONTENT}}</div>',
            "back_html": '<div class="card-container">{{CONTENT}}</div>',
        },
        ask_fn=_fake_ask,
    ))
    assert len(prompts_seen) == 2
    assert "МЕРТВИЙ СЕЛЕКТОР ДЛЯ ПОЛЯ ПИТАННЯ" in prompts_seen[1]
    assert ".anki-question::before" in prompts_seen[1]
    assert res["style_proposal"] is not None
    proposed_css = res["style_proposal"]["proposed_css"]
    assert ".anki-question::before" in proposed_css
    assert '[data-field*="Питання"] .anki-field-name' not in proposed_css


def test_style_editor_allows_unrelated_patch_on_style_with_preexisting_dead_selector() -> None:
    """Непов'язана правка на стилі зі старим мертвим селектором проходить за 1 виклик без блокування."""
    import services.style_editor as style_editor

    orig_css = (
        ".card { font-size: 18px; color: #fff; }\n"
        '[data-field*="Питання"] .anki-field-name { background: #333; }\n'
    )
    calls = 0

    async def _fake_ask(**kwargs):
        nonlocal calls
        calls += 1
        return json.dumps({
            "action": "patch_style",
            "reply": "Збільшив розмір шрифту",
            "css_patches": [{
                "search": ".card { font-size: 18px; color: #fff; }",
                "replace": ".card { font-size: 22px; color: #fff; }",
            }],
        }, ensure_ascii=False)

    res = asyncio.run(style_editor.run_style_brain(
        message="збільш шрифт до 22px",
        style_obj={"id": "legacy", "name": "Legacy", "css": orig_css},
        ask_fn=_fake_ask,
    ))
    assert calls == 1
    assert res["style_proposal"] is not None
    assert "font-size: 22px" in res["style_proposal"]["proposed_css"]


def test_style_editor_prompt_documents_question_dom_without_field_name() -> None:
    """STYLE_SYSTEM_PROMPT і _build_style_prompt явно документують відсутність .anki-field-name у 1-го поля."""
    from services.style_editor import STYLE_SYSTEM_PROMPT, _build_style_prompt

    assert ".anki-question::before" in STYLE_SYSTEM_PROMPT
    assert "НЕМАЄ" in STYLE_SYSTEM_PROMPT and ".anki-field-name" in STYLE_SYSTEM_PROMPT

    built = _build_style_prompt(
        "додай сакуру",
        {
            "name": "Twilight Sakura Glass",
            "fields": ["Питання", "Відповідь"],
            "css": ".card {}",
            "front_html": '<div class="card-container">{{CONTENT}}</div>',
            "back_html": '<div class="card-container">{{CONTENT}}</div>',
        },
    )
    assert "<<<INNER_CONTENT_DOM>>>" in built
    assert '<div class="anki-question anki-field-1" data-field="Питання">{{Питання}}</div>' in built
    assert '<div class="anki-field-name label">Відповідь</div>' in built
