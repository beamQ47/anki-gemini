"""Tests for Block A (security fixes) and Block B (Gemini API quota optimizations)."""

import asyncio
import json
import os
import sys
import uuid

import pytest
from fastapi.testclient import TestClient

ROOT_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if ROOT_DIR not in sys.path:
    sys.path.insert(0, ROOT_DIR)

import api.dependencies as auth_deps
import api.routes.chat as chat_route
import main
import services.gemini as gemini_svc
import services.style_media as style_media
from services.deck_editor import run_deck_brain
from services.process_monitor import ProcessMonitor
from services.rate_limit import UserRateLimiter, get_chat_rate_limiter
from services.sanitize import sanitize_card_css, sanitize_card_html
from services.style_editor import apply_text_patches, find_external_urls


def test_sanitize_card_html_strips_xss_and_preserves_anki_and_svg() -> None:
    dirty = (
        '<div class="wrap" onclick="alert(1)">'
        '<script>fetch("https://evil.test")</script>'
        '<iframe src="https://evil.test"></iframe>'
        '<img src="javascript:alert(2)" onerror="alert(3)">'
        '<a href="javascript:void(0)">bad</a>'
        '<svg viewBox="0 0 10 10"><circle cx="5" cy="5" r="4"></circle></svg>'
        '{{#Пояснення}}<div>{{Питання}}</div>{{/Пояснення}}'
        '</div>'
    )
    clean = sanitize_card_html(dirty)
    assert "<script" not in clean.lower()
    assert "fetch(" not in clean
    assert "<iframe" not in clean.lower()
    assert "onclick" not in clean.lower()
    assert "onerror" not in clean.lower()
    assert "javascript:" not in clean.lower()
    assert '<svg viewBox="0 0 10 10">' in clean
    assert "<circle" in clean
    assert "{{#Пояснення}}" in clean
    assert "{{Питання}}" in clean
    assert "{{/Пояснення}}" in clean


def test_sanitize_card_css_and_find_external_urls() -> None:
    dirty_css = (
        '@import "https://evil.test/steal.css";\n'
        "@import url('https://fonts.googleapis.com/css2?family=Inter');\n"
        "@import url('font.css');\n"
        ".card { background: url('//evil.test/bg.png'); width: expression(alert(1)); }\n"
        '.ok { background: url("data:image/svg+xml;base64,PHN2Zz48L3N2Zz4="); }'
    )
    ext = find_external_urls(dirty_css)
    assert any("evil.test/steal.css" in u for u in ext)
    assert any("//evil.test/bg.png" in u for u in ext)
    assert not any("fonts.googleapis.com" in u for u in ext)

    clean_css = sanitize_card_css(dirty_css)
    assert "evil.test" not in clean_css
    assert "expression(" not in clean_css
    assert "fonts.googleapis.com" in clean_css
    assert "font.css" in clean_css
    assert "data:image/svg+xml;base64," in clean_css


def test_process_monitor_job_id_isolation_and_event_filtering() -> None:
    mon = ProcessMonitor(gemini_svc.MODEL_CHAIN)
    j1 = mon.create_job("user-1", "c1", "universal", "secret prompt 1", job_id="shared-job-id")
    j2 = mon.create_job("user-2", "c2", "universal", "secret prompt 2", job_id="shared-job-id")

    assert j1["job_id"] == "shared-job-id"
    assert j2["job_id"] != "shared-job-id"
    assert mon.get_job("shared-job-id", user_id="user-1") is not None
    assert mon.get_job("shared-job-id", user_id="user-2") is None

    mon.log_event("Колода «Приватна 1»: батч 1/2", level="info", user_id="user-1")
    mon.log_event("Колода «Приватна 2»: батч 1/2", level="info", user_id="user-2")
    mon.log_event("Загальна подія", level="info")

    u1_texts = [e["text"] for e in mon.get_status("user-1")["events"]]
    u2_texts = [e["text"] for e in mon.get_status("user-2")["events"]]
    assert any("Приватна 1" in t for t in u1_texts)
    assert not any("Приватна 2" in t for t in u1_texts)
    assert any("Загальна подія" in t for t in u1_texts)
    assert not any("Приватна 1" in t for t in u2_texts)


def test_process_status_requires_auth() -> None:
    with TestClient(main.app) as client:
        res = client.get("/api/system/process-status")
        assert res.status_code == 401


def test_metrics_endpoint_protection(monkeypatch: pytest.MonkeyPatch) -> None:
    with TestClient(main.app) as client:
        monkeypatch.delenv("METRICS_TOKEN", raising=False)
        assert client.get("/metrics").status_code == 404

        monkeypatch.setenv("METRICS_TOKEN", "secret-metrics-123")
        assert client.get("/metrics").status_code == 403
        assert client.get("/metrics", headers={"X-Metrics-Token": "wrong"}).status_code == 403

        ok_res = client.get("/metrics", headers={"Authorization": "Bearer secret-metrics-123"})
        assert ok_res.status_code == 200
        assert "python_" in ok_res.text or "process_" in ok_res.text or "http_" in ok_res.text


def test_rate_limiter_per_user_and_endpoint() -> None:
    limiter = UserRateLimiter(per_minute=2, per_day=5)
    assert limiter.check_and_record("u1") == (True, 0)
    assert limiter.check_and_record("u1") == (True, 0)
    allowed, retry_after = limiter.check_and_record("u1")
    assert allowed is False
    assert retry_after >= 1
    assert limiter.check_and_record("u2") == (True, 0)


def test_chat_endpoint_returns_429_when_rate_limited(monkeypatch: pytest.MonkeyPatch) -> None:
    limiter = get_chat_rate_limiter()
    limiter.reset()
    monkeypatch.setenv("CHAT_RATE_LIMIT_PER_MIN", "1")
    monkeypatch.setenv("CHAT_RATE_LIMIT_PER_DAY", "10")

    orig_ask = chat_route.ask_ai

    async def fake_ask(*args, **kwargs):
        return '{"deck_name": "T", "model": {"fields": ["Q", "A"]}, "cards": [{"fields": {"Q": "1", "A": "2"}}]}'

    chat_route.ask_ai = fake_ask
    main.app.dependency_overrides[auth_deps.current_user_id] = lambda: "user-rl-1"
    try:
        with TestClient(main.app) as client:
            r1 = client.post("/api/chat", data={"message": "hi", "history": "[]"})
            assert r1.status_code == 200
            r2 = client.post("/api/chat", data={"message": "hi again", "history": "[]"})
            assert r2.status_code == 429
            assert "Retry-After" in r2.headers
    finally:
        chat_route.ask_ai = orig_ask
        main.app.dependency_overrides.pop(auth_deps.current_user_id, None)
        limiter.reset()


def test_style_media_magic_bytes_and_owner_idor(tmp_path) -> None:
    orig_dir = style_media.STYLE_MEDIA_DIR
    style_media.STYLE_MEDIA_DIR = str(tmp_path)
    try:
        with pytest.raises(ValueError):
            style_media.save_uploaded_style_background(
                b"<html><script>alert(1)</script></html>",
                content_type="image/png",
                filename="fake.png",
                user_id="user-a",
            )

        png_name, png_url = style_media.save_uploaded_style_background(
            b"\x89PNG\r\n\x1a\nvalid-png-payload",
            content_type="application/octet-stream",
            filename="pic.bin",
            user_id="user-a",
        )
        assert png_name.endswith(".png")
        assert style_media.resolve_style_media_path(png_name, user_id="user-a") is not None
        assert style_media.resolve_style_media_path(png_name, user_id="user-b") is None

        evil_css = f'.card {{ background-image: url("{png_url}"); }}'
        assert style_media.collect_style_media_paths(css=evil_css, user_id="user-b") == []
        assert len(style_media.collect_style_media_paths(css=evil_css, user_id="user-a")) == 1
    finally:
        style_media.STYLE_MEDIA_DIR = orig_dir


def test_gemini_ask_ai_omits_raw_style_css_and_disables_deck_thinking(monkeypatch: pytest.MonkeyPatch) -> None:
    captured_calls: list[dict] = []

    class _FakeModels:
        async def generate_content(self, model=None, config=None, contents=None):
            captured_calls.append({"model": model, "config": config, "contents": contents})
            return type("R", (), {"text": '{"cards":[{"Q":"1","A":"2"}]}'})()

    class _FakeClient:
        class aio:
            models = _FakeModels()

    orig_client = gemini_svc.client
    orig_chain = list(gemini_svc.MODEL_CHAIN)
    try:
        gemini_svc.client = _FakeClient()
        gemini_svc.MODEL_CHAIN = ["gemini-3.8-flash"]

        large_css = ".card { color: #123456; " + ("/* pad */ " * 500) + "}"
        asyncio.run(
            gemini_svc.ask_ai(
                "Зроби картки",
                [],
                None,
                None,
                style_name="Cyber",
                style_css=large_css,
                brain_mode="universal",
                user_chain=[{"name": "gemini-3.8-flash", "enabled": True}],
            )
        )
        assert "/* pad */" not in captured_calls[0]["contents"][0]
        assert "Cyber" in captured_calls[0]["contents"][0]

        asyncio.run(
            gemini_svc.ask_ai(
                "Онови",
                [],
                None,
                None,
                brain_mode="deck",
                user_chain=[{"name": "gemini-3.8-flash", "enabled": True}],
            )
        )
        assert getattr(captured_calls[1]["config"], "thinking_config", None) is None
    finally:
        gemini_svc.client = orig_client
        gemini_svc.MODEL_CHAIN = orig_chain


def test_deck_editor_dynamic_batching_and_short_index_mapping() -> None:
    notes = [
        {"id": str(uuid.uuid4()), "values": {"Питання": f"Q{i}", "Відповідь": f"A{i}"}}
        for i in range(45)
    ]
    deck_obj = {
        "id": str(uuid.uuid4()),
        "title": "Велика",
        "fieldNames": ["Питання", "Відповідь"],
        "cards": notes,
    }
    prompts_seen: list[str] = []

    async def fake_ask(**kwargs):
        prompts_seen.append(kwargs["prompt_text"])
        return json.dumps(
            {
                "reply": "Оновив 2-гу нотатку",
                "operations": [
                    {"op": "update", "note_id": "2", "fields": {"Відповідь": "A1_edited"}},
                ],
            },
            ensure_ascii=False,
        )

    res = asyncio.run(run_deck_brain("Онови Q1", deck_obj, fake_ask))
    # 45 small notes fit into 1 dynamic batch instead of 3 fixed-15 batches
    assert len(prompts_seen) == 1
    assert notes[1]["id"] not in prompts_seen[0]
    ops = res["deck_proposal"]["operations"]
    assert len(ops) == 1
    assert ops[0]["note_id"] == notes[1]["id"]
    assert ops[0]["fields"]["Відповідь"] == "A1_edited"


def test_style_editor_whitespace_normalized_patch() -> None:
    css = ".card {\n    color:   #e2e8f0;\n    font-size: 18px;\n}"
    patched, applied, missing = apply_text_patches(
        css,
        [{"search": ".card { color: #e2e8f0; font-size: 18px; }", "replace": ".card { color: #fff; font-size: 18px; }"}],
    )
    assert len(applied) == 1
    assert missing == []
    assert "color: #fff;" in patched
