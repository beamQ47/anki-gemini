"""Тести мультипровайдерної архітектури (Gemini + Groq + OpenRouter), Auto-Discovery,
пер-режимних ланцюжків, автопропуску несумісних моделей, cooldown та SSE-стрімінгу.
"""

from __future__ import annotations

import asyncio
import json
import os
import sys
from typing import Any

import httpx
import pytest
from fastapi.testclient import TestClient

ROOT_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if ROOT_DIR not in sys.path:
    sys.path.insert(0, ROOT_DIR)

import api.dependencies as auth_deps
import db as database
import services.gemini as gemini_svc
from main import app
from services.model_catalog import (
    BRAIN_MODES,
    ModelSpec,
    apply_cooldown_ordering,
    build_default_chain_for_mode,
    clear_cooldowns,
    clear_model_cooldown,
    extract_quota_reset_info,
    get_model_quota_status,
    is_model_on_cooldown,
    mark_model_cooldown,
    parse_duration_seconds,
    parse_groq_models_payload,
    parse_openrouter_free_models_payload,
)
from services.openai_compat import (
    OpenAICompatError,
    normalize_openai_finish_reason,
    stream_openai_compat,
)


def test_parse_openrouter_strictly_free_only() -> None:
    payload = {
        "data": [
            {
                "id": "anthropic/claude-sonnet-4",
                "context_length": 200000,
                "pricing": {"prompt": "0.000003", "completion": "0.000015"},
                "architecture": {"input_modalities": ["text", "image"], "output_modalities": ["text"]},
            },
            {
                "id": "nvidia/nemotron-3-ultra-550b-a55b:free",
                "context_length": 256000,
                "pricing": {"prompt": "0", "completion": "0"},
                "architecture": {"input_modalities": ["text"], "output_modalities": ["text"]},
            },
            {
                "id": "google/gemma-4-31b-it:free",
                "context_length": 128000,
                "pricing": {"prompt": "0.0", "completion": "0.0"},
                "architecture": {"input_modalities": ["text", "image"], "output_modalities": ["text"]},
            },
            {
                "id": "some/paid-fake:free",
                "context_length": 64000,
                "pricing": {"prompt": "0.001", "completion": "0.002"},
            },
            {
                "id": "some/image-only:free",
                "pricing": {"prompt": "0", "completion": "0"},
                "architecture": {"input_modalities": ["text"], "output_modalities": ["image"]},
            },
        ]
    }
    specs = parse_openrouter_free_models_payload(payload)
    ids = {s.id for s in specs}

    assert "openrouter/anthropic/claude-sonnet-4" not in ids
    assert "openrouter/some/paid-fake:free" not in ids
    assert "openrouter/some/image-only:free" not in ids
    assert "openrouter/nvidia/nemotron-3-ultra-550b-a55b:free" in ids
    assert "openrouter/google/gemma-4-31b-it:free" in ids
    assert "openrouter/openrouter/free" in ids

    by_id = {s.id: s for s in specs}
    assert by_id["openrouter/nvidia/nemotron-3-ultra-550b-a55b:free"].tier == "smart"
    assert by_id["openrouter/google/gemma-4-31b-it:free"].supports_vision is True


def test_parse_groq_filters_audio_and_classifies_tiers() -> None:
    payload = {
        "data": [
            {"id": "openai/gpt-oss-120b", "active": True, "context_window": 131072},
            {"id": "llama-3.3-70b-versatile", "active": True, "context_window": 131072},
            {"id": "llama-3.1-8b-instant", "active": True, "context_window": 131072},
            {"id": "openai/gpt-oss-20b", "active": True, "context_window": 131072},
            {"id": "whisper-large-v3", "active": True},
            {"id": "playai-tts", "active": True},
            {"id": "meta-llama/llama-guard-4-12b", "active": True},
            {"id": "deprecated-model", "active": False},
        ]
    }
    specs = parse_groq_models_payload(payload)
    by_id = {s.id: s for s in specs}

    assert "groq/whisper-large-v3" not in by_id
    assert "groq/playai-tts" not in by_id
    assert "groq/meta-llama/llama-guard-4-12b" not in by_id
    assert "groq/deprecated-model" not in by_id

    assert by_id["groq/openai/gpt-oss-120b"].tier == "smart"
    assert by_id["groq/llama-3.3-70b-versatile"].tier == "smart"
    assert by_id["groq/llama-3.1-8b-instant"].tier == "fast"
    assert by_id["groq/openai/gpt-oss-20b"].tier == "fast"


def test_default_presets_distinguish_smart_and_fast_modes() -> None:
    sample_catalog: dict[str, ModelSpec] = {
        "gemini-4-hydrogen": ModelSpec("gemini-4-hydrogen", "gemini", "gemini-4-hydrogen", "smart", True, True),
        "gemini-3-flash-preview": ModelSpec("gemini-3-flash-preview", "gemini", "gemini-3-flash-preview", "smart", True, True),
        "gemini-3.1-flash-lite": ModelSpec("gemini-3.1-flash-lite", "gemini", "gemini-3.1-flash-lite", "fast", True, True),
        "gemma-4-26b-a4b-it": ModelSpec("gemma-4-26b-a4b-it", "gemini", "gemma-4-26b-a4b-it", "fast", False, False),
        "groq/openai/gpt-oss-120b": ModelSpec("groq/openai/gpt-oss-120b", "groq", "openai/gpt-oss-120b", "smart", False, False),
        "groq/openai/gpt-oss-20b": ModelSpec("groq/openai/gpt-oss-20b", "groq", "openai/gpt-oss-20b", "fast", False, False),
        "groq/llama-3.1-8b-instant": ModelSpec("groq/llama-3.1-8b-instant", "groq", "llama-3.1-8b-instant", "fast", False, False),
        "openrouter/nvidia/nemotron-3-ultra-550b-a55b:free": ModelSpec(
            "openrouter/nvidia/nemotron-3-ultra-550b-a55b:free",
            "openrouter",
            "nvidia/nemotron-3-ultra-550b-a55b:free",
            "smart",
            False,
            False,
        ),
        "openrouter/openrouter/free": ModelSpec(
            "openrouter/openrouter/free", "openrouter", "openrouter/free", "fast", True, False
        ),
    }

    univ = build_default_chain_for_mode("universal", catalog=sample_catalog)
    style = build_default_chain_for_mode("style", catalog=sample_catalog)
    deck = build_default_chain_for_mode("deck", catalog=sample_catalog)
    imp = build_default_chain_for_mode("import", catalog=sample_catalog)

    # universal і style починаються зі Smart-моделей
    assert sample_catalog[univ[0]].tier == "smart"
    assert sample_catalog[univ[1]].tier == "smart"
    assert sample_catalog[style[0]].tier == "smart"
    assert "gemma-4-26b-a4b-it" not in style

    # deck і import починаються з Fast-моделей
    assert sample_catalog[deck[0]].tier == "fast"
    assert sample_catalog[deck[1]].tier == "fast"
    assert sample_catalog[imp[0]].tier == "fast"


def test_db_payload_parser_supports_v1_list_and_v2_modes() -> None:
    v1 = [{"name": "gemini-3.1-flash-lite", "enabled": True}]
    parsed_v1 = database._parse_user_model_chains_payload(v1)
    assert list(parsed_v1.keys()) == ["universal"]
    assert parsed_v1["universal"][0]["name"] == "gemini-3.1-flash-lite"

    v2 = {
        "version": 2,
        "modes": {
            "universal": [{"name": "gemini-4-hydrogen", "enabled": True}],
            "deck": [{"name": "groq/llama-3.1-8b-instant", "enabled": True}],
        },
    }
    parsed_v2 = database._parse_user_model_chains_payload(json.dumps(v2))
    assert parsed_v2["universal"][0]["name"] == "gemini-4-hydrogen"
    assert parsed_v2["deck"][0]["name"] == "groq/llama-3.1-8b-instant"


def test_cooldown_moves_rate_limited_model_to_tail() -> None:
    clear_cooldowns()
    mark_model_cooldown("groq/openai/gpt-oss-120b", seconds=60)
    assert is_model_on_cooldown("groq/openai/gpt-oss-120b") is True
    reordered = apply_cooldown_ordering(
        ["groq/openai/gpt-oss-120b", "gemini-4-hydrogen", "openrouter/openrouter/free"]
    )
    assert reordered == ["gemini-4-hydrogen", "openrouter/openrouter/free", "groq/openai/gpt-oss-120b"]
    clear_cooldowns()


def test_openai_compat_sse_streaming_content_reasoning_and_max_tokens() -> None:
    sse_lines = [
        'data: {"choices":[{"delta":{"reasoning":"Спочатку проаналізуємо термін."}}]}\n\n',
        'data: {"choices":[{"delta":{"content":"{\\"deck_name\\": \\"Фізика\\""}}]}\n\n',
        'data: {"choices":[{"delta":{"content":", \\"cards\\": []}"},"finish_reason":"length"}],"usage":{"prompt_tokens":120,"completion_tokens":45}}\n\n',
        "data: [DONE]\n\n",
    ]
    body_bytes = "".join(sse_lines).encode("utf-8")

    def handler(request: httpx.Request) -> httpx.Response:
        assert request.headers["Authorization"] == "Bearer test-groq-key"
        return httpx.Response(200, content=body_bytes, headers={"content-type": "text/event-stream"})

    transport = httpx.MockTransport(handler)
    seen_thoughts: list[str] = []

    async def _run() -> Any:
        async with httpx.AsyncClient(transport=transport) as client:
            return await stream_openai_compat(
                provider="groq",
                api_key="test-groq-key",
                api_model="openai/gpt-oss-120b",
                system_instruction="sys",
                user_text="hello",
                on_thoughts=lambda t: seen_thoughts.append(t),
                http_client=client,
            )

    res = asyncio.run(_run())
    assert res.text == '{"deck_name": "Фізика", "cards": []}'
    assert "проаналізуємо" in res.thoughts
    assert seen_thoughts
    assert res.finish_reason == "MAX_TOKENS"
    assert res.prompt_tokens == 120
    assert res.completion_tokens == 45
    assert normalize_openai_finish_reason("stop") == "STOP"


def test_cross_provider_failover_and_pdf_skip(monkeypatch: pytest.MonkeyPatch) -> None:
    clear_cooldowns()
    monkeypatch.setenv("GROQ_API_KEY", "fake-groq-key")
    monkeypatch.setenv("OPENROUTER_API_KEY", "fake-or-key")

    calls: list[str] = []

    async def fake_stream_openai_compat(**kwargs: Any) -> Any:
        model_key = f"{kwargs['provider']}/{kwargs['api_model']}"
        calls.append(model_key)
        if kwargs["provider"] == "groq":
            raise OpenAICompatError("groq", 429, "rate limit exceeded")
        from services.openai_compat import OpenAICompatResult
        return OpenAICompatResult(text="Відповідь від OpenRouter", finish_reason="STOP")

    monkeypatch.setattr(gemini_svc, "stream_openai_compat", fake_stream_openai_compat)

    # 1. Groq дає 429 -> перемикання на OpenRouter -> успіх (без Gemini клієнта!)
    saved_client = gemini_svc.client
    gemini_svc.client = None
    try:
        reply = asyncio.run(
            gemini_svc.ask_ai(
                "Створи картки",
                [],
                None,
                None,
                user_chain=[
                    {"name": "groq/openai/gpt-oss-120b", "enabled": True},
                    {"name": "openrouter/nvidia/nemotron-3-ultra-550b-a55b:free", "enabled": True},
                ],
            )
        )
        assert reply == "Відповідь від OpenRouter"
        assert calls == [
            "groq/openai/gpt-oss-120b",
            "openrouter/nvidia/nemotron-3-ultra-550b-a55b:free",
        ]
        assert is_model_on_cooldown("groq/openai/gpt-oss-120b") is True

        # 2. PDF-файл має автоматично пропустити Groq і OpenRouter та піти на Gemini
        calls.clear()
        gemini_calls: list[str] = []

        class FakeModels:
            async def generate_content(self, model=None, config=None, contents=None):
                gemini_calls.append(model)
                return type("R", (), {"text": "PDF прочитано Gemini"})()

        gemini_svc.client = type("C", (), {"aio": type("A", (), {"models": FakeModels()})()})()
        pdf_reply = asyncio.run(
            gemini_svc.ask_ai(
                "Оброби PDF",
                [],
                b"%PDF-1.4 fake",
                "application/pdf",
                user_chain=[
                    {"name": "groq/openai/gpt-oss-120b", "enabled": True},
                    {"name": "openrouter/openrouter/free", "enabled": True},
                    {"name": "gemini-4-hydrogen", "enabled": True},
                ],
            )
        )
        assert pdf_reply == "PDF прочитано Gemini"
        assert calls == []
        assert gemini_calls == ["gemini-4-hydrogen"]
    finally:
        gemini_svc.client = saved_client
        clear_cooldowns()


def test_per_mode_model_chain_api_allows_custom_length(monkeypatch: pytest.MonkeyPatch) -> None:
    store: dict[str, dict[str, list[dict[str, Any]]]] = {}

    async def fake_get_all(uid: str) -> dict[str, list[dict[str, Any]]]:
        return dict(store.get(uid, {}))

    async def fake_set(uid: str, models: list[dict[str, Any]], brain_mode: str = "universal") -> list[dict[str, Any]]:
        store.setdefault(uid, {})[brain_mode] = list(models)
        return list(models)

    async def fake_delete(uid: str, brain_mode: str | None = None) -> bool:
        if brain_mode:
            return store.get(uid, {}).pop(brain_mode, None) is not None
        return store.pop(uid, None) is not None

    async def fake_refresh(force: bool = False) -> dict[str, ModelSpec]:
        return {
            "gemini-4-hydrogen": ModelSpec("gemini-4-hydrogen", "gemini", "gemini-4-hydrogen", "smart", True, True),
            "groq/openai/gpt-oss-20b": ModelSpec("groq/openai/gpt-oss-20b", "groq", "openai/gpt-oss-20b", "fast", False, False),
            "groq/llama-3.1-8b-instant": ModelSpec("groq/llama-3.1-8b-instant", "groq", "llama-3.1-8b-instant", "fast", False, False),
        }

    monkeypatch.setattr(database, "get_all_user_model_chains", fake_get_all)
    monkeypatch.setattr(database, "set_user_model_chain", fake_set)
    monkeypatch.setattr(database, "delete_user_model_chain", fake_delete)
    import api.routes.health as health_route
    monkeypatch.setattr(health_route, "refresh_catalog", fake_refresh)

    app.dependency_overrides[auth_deps.current_user_id] = lambda: "test-user-1"
    try:
        client = TestClient(app)

        # Користувач ставить рівно 2 моделі для режиму deck
        put_res = client.put(
            "/api/system/model-chain",
            json={
                "mode": "deck",
                "models": [
                    {"name": "groq/openai/gpt-oss-20b", "enabled": True},
                    {"name": "groq/llama-3.1-8b-instant", "enabled": True},
                ],
            },
        )
        assert put_res.status_code == 200
        data = put_res.json()
        assert data["mode"] == "deck"
        assert data["is_custom"] is True
        # Не дописує зайві моделі — зберігає рівно 2 обрані!
        assert [m["name"] for m in data["models"]] == [
            "groq/openai/gpt-oss-20b",
            "groq/llama-3.1-8b-instant",
        ]
        # Режим universal лишився на пресеті
        assert data["modes"]["universal"]["is_custom"] is False

        # Доступний каталог
        avail = client.get("/api/system/models/available")
        assert avail.status_code == 200
        avail_data = avail.json()
        assert len(avail_data["models"]) == 3
        assert set(avail_data["presets"].keys()) == set(BRAIN_MODES)

        # Скидання тільки deck
        del_res = client.delete("/api/system/model-chain?mode=deck")
        assert del_res.status_code == 200
        assert del_res.json()["is_custom"] is False
    finally:
        app.dependency_overrides.pop(auth_deps.current_user_id, None)


def test_thoughts_draft_is_never_returned_as_final_and_clean_fallback_runs(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Чорновий JSON у thoughts не підміняє фінальну відповідь; наступна модель отримує чистий запит без урізання reasoning."""
    clear_cooldowns()
    monkeypatch.setenv("OPENROUTER_API_KEY", "fake-or-key")
    monkeypatch.setenv("GROQ_API_KEY", "fake-groq-key")

    from services.openai_compat import OpenAICompatResult, OpenAICompatTimeoutError

    seen_prompts: list[str] = []
    seen_efforts: list[str | None] = []

    async def fake_stream(**kwargs: Any) -> Any:
        seen_prompts.append(kwargs["user_text"])
        seen_efforts.append(kwargs.get("reasoning_effort"))
        if kwargs["provider"] == "openrouter":
            raise OpenAICompatTimeoutError(
                "idle_chunk_timeout",
                partial_text="",
                partial_thoughts='```json\n{"action": "redesign_style", "reply": "Чернетка [SVG_CODE_HERE]"}\n```',
            )
        return OpenAICompatResult(text='{"action": "redesign_style", "reply": "Чистий фінальний стиль"}', finish_reason="STOP")

    monkeypatch.setattr(gemini_svc, "stream_openai_compat", fake_stream)
    saved_client = gemini_svc.client
    gemini_svc.client = None
    try:
        res = asyncio.run(
            gemini_svc.ask_ai(
                "Зроби японський стиль",
                [],
                None,
                None,
                brain_mode="style",
                user_chain=[
                    {"name": "openrouter/nvidia/nemotron-3-ultra-550b-a55b:free", "enabled": True},
                    {"name": "groq/llama-3.3-70b-versatile", "enabled": True},
                ],
            )
        )
        parsed = json.loads(res)
        assert parsed["reply"] == "Чистий фінальний стиль"
        assert len(seen_prompts) == 2
        # Чистий запит без підмішаних чужих роздумів і без урізання reasoning
        assert seen_prompts[0] == seen_prompts[1]
        assert seen_efforts == [None, None]
    finally:
        gemini_svc.client = saved_client
        clear_cooldowns()


def test_classify_413_and_universal_preserves_smart_order(monkeypatch: pytest.MonkeyPatch) -> None:
    """413 класифікується як payload_too_large, а universal чесно проходить усі Smart-моделі по порядку без Fast Rescue."""
    clear_cooldowns()
    assert (
        gemini_svc.classify_gemini_error(
            OpenAICompatError("groq", 413, "Request Entity Too Large"),
            "413 Request Entity Too Large",
        )
        == "payload_too_large"
    )

    monkeypatch.setenv("GROQ_API_KEY", "fake-groq-key")
    monkeypatch.setenv("OPENROUTER_API_KEY", "fake-or-key")

    from services.openai_compat import OpenAICompatResult

    order: list[str] = []

    async def fake_stream(**kwargs: Any) -> Any:
        mid = f"{kwargs['provider']}/{kwargs['api_model']}"
        order.append(mid)
        if mid in ("groq/openai/gpt-oss-120b", "groq/llama-3.3-70b-versatile"):
            raise OpenAICompatError("groq", 503, "overloaded")
        return OpenAICompatResult(text="Якісна відповідь Smart-моделі", finish_reason="STOP")

    monkeypatch.setattr(gemini_svc, "stream_openai_compat", fake_stream)
    saved_client = gemini_svc.client
    gemini_svc.client = None
    try:
        res = asyncio.run(
            gemini_svc.ask_ai(
                "Створи картки",
                [],
                None,
                None,
                brain_mode="universal",
                user_chain=[
                    {"name": "groq/openai/gpt-oss-120b", "enabled": True},
                    {"name": "groq/llama-3.3-70b-versatile", "enabled": True},
                    {"name": "openrouter/nvidia/nemotron-3-ultra-550b-a55b:free", "enabled": True},
                    {"name": "groq/openai/gpt-oss-20b", "enabled": True},
                ],
            )
        )
        assert res == "Якісна відповідь Smart-моделі"
        # Не перестрибує Smart Nemotron на Fast gpt-oss-20b
        assert order == [
            "groq/openai/gpt-oss-120b",
            "groq/llama-3.3-70b-versatile",
            "openrouter/nvidia/nemotron-3-ultra-550b-a55b:free",
        ]
    finally:
        gemini_svc.client = saved_client
        clear_cooldowns()


def test_parse_duration_seconds_variants() -> None:
    assert parse_duration_seconds("42s") == pytest.approx(42.0)
    assert parse_duration_seconds("34.5s") == pytest.approx(34.5)
    assert parse_duration_seconds("2m59.56s") == pytest.approx(179.56)
    assert parse_duration_seconds("1h12m3s") == pytest.approx(4323.0)
    assert parse_duration_seconds("500ms") == pytest.approx(0.5)
    assert parse_duration_seconds("15") == pytest.approx(15.0)
    assert parse_duration_seconds("") is None
    assert parse_duration_seconds("unknown") is None


def test_extract_quota_reset_info_for_groq_openrouter_and_gemini() -> None:
    import time

    # 1. Groq заголовки
    groq_err = OpenAICompatError(
        "groq",
        429,
        "Rate limit reached",
        headers={
            "x-ratelimit-remaining-requests": "0",
            "x-ratelimit-reset-requests": "2m30s",
            "x-ratelimit-remaining-tokens": "5000",
            "x-ratelimit-reset-tokens": "5s",
        },
    )
    sec, scope, est = extract_quota_reset_info("groq", groq_err, str(groq_err))
    assert sec == pytest.approx(150.0)
    assert scope == "minute"
    assert est is False

    # Groq retry-after
    groq_retry_after = OpenAICompatError(
        "groq",
        429,
        "Rate limit reached",
        headers={"retry-after": "45"},
    )
    sec, scope, est = extract_quota_reset_info("groq", groq_retry_after, str(groq_retry_after))
    assert sec == pytest.approx(45.0)
    assert scope == "minute"
    assert est is False

    # 2. OpenRouter x-ratelimit-reset (Unix ms & Unix sec)
    future_ms = int((time.time() + 180) * 1000)
    or_err_ms = OpenAICompatError(
        "openrouter",
        429,
        "free-models-per-day exceeded",
        headers={"x-ratelimit-reset": str(future_ms)},
    )
    sec, scope, est = extract_quota_reset_info("openrouter", or_err_ms, str(or_err_ms))
    assert 170.0 <= sec <= 185.0
    assert scope == "day"
    assert est is False

    future_sec = int(time.time() + 90)
    or_err_sec = OpenAICompatError(
        "openrouter",
        429,
        "rate limit",
        headers={"x-ratelimit-reset": str(future_sec)},
    )
    sec, scope, est = extract_quota_reset_info("openrouter", or_err_sec, str(or_err_sec))
    assert 80.0 <= sec <= 95.0
    assert scope == "minute"
    assert est is False

    # 3. Gemini текст помилки: retryDelay, Please retry in..., PerDay fallback
    sec, scope, est = extract_quota_reset_info(
        "gemini",
        RuntimeError('429 RESOURCE_EXHAUSTED {"retryDelay": "42s"}'),
        '429 RESOURCE_EXHAUSTED {"retryDelay": "42s"}',
    )
    assert sec == pytest.approx(42.0)
    assert scope == "minute"
    assert est is False

    sec, scope, est = extract_quota_reset_info(
        "gemini",
        RuntimeError("Quota exceeded. Please retry in 34.5s."),
        "Quota exceeded. Please retry in 34.5s.",
    )
    assert sec == pytest.approx(34.5)
    assert scope == "minute"
    assert est is False

    sec, scope, est = extract_quota_reset_info(
        "gemini",
        RuntimeError("429 Quota exceeded for quota metric GenerateRequestsPerDayPerProjectPerModel-FreeTier"),
        "429 Quota exceeded for quota metric GenerateRequestsPerDayPerProjectPerModel-FreeTier",
    )
    assert 60.0 <= sec <= 86400.0
    assert scope == "day"
    assert est is True


def test_quota_vs_overload_cooldown_and_clear_on_success() -> None:
    clear_cooldowns()
    try:
        # Overload (503/timeout) НЕ виставляє quota_status
        mark_model_cooldown("gemini-4-hydrogen", seconds=25, kind="overload")
        assert is_model_on_cooldown("gemini-4-hydrogen") is True
        assert get_model_quota_status("gemini-4-hydrogen") is None

        # Quota (429) виставляє quota_status
        mark_model_cooldown(
            "gemini-4-hydrogen",
            seconds=120,
            kind="quota",
            scope="minute",
            is_estimated=False,
        )
        qs = get_model_quota_status("gemini-4-hydrogen")
        assert qs is not None
        assert qs["exhausted"] is True
        assert 115 <= qs["retry_after_sec"] <= 120
        assert qs["scope"] == "minute"
        assert qs["is_estimated"] is False

        # Коротший overload не затирає довший quota cooldown
        mark_model_cooldown("gemini-4-hydrogen", seconds=25, kind="overload")
        qs_after = get_model_quota_status("gemini-4-hydrogen")
        assert qs_after is not None
        assert qs_after["exhausted"] is True

        # Успішна відповідь очищує cooldown
        clear_model_cooldown("gemini-4-hydrogen")
        assert get_model_quota_status("gemini-4-hydrogen") is None
        assert is_model_on_cooldown("gemini-4-hydrogen") is False
    finally:
        clear_cooldowns()


def test_system_endpoints_expose_quota_status(monkeypatch: pytest.MonkeyPatch) -> None:
    clear_cooldowns()
    store: dict[str, dict[str, list[dict[str, Any]]]] = {}

    async def fake_get_all(uid: str) -> dict[str, list[dict[str, Any]]]:
        return dict(store.get(uid, {}))

    async def fake_refresh(force: bool = False) -> dict[str, ModelSpec]:
        return {
            "gemini-4-hydrogen": ModelSpec("gemini-4-hydrogen", "gemini", "gemini-4-hydrogen", "smart", True, True),
            "groq/openai/gpt-oss-20b": ModelSpec("groq/openai/gpt-oss-20b", "groq", "openai/gpt-oss-20b", "fast", False, False),
        }

    monkeypatch.setattr(database, "get_all_user_model_chains", fake_get_all)
    import api.routes.health as health_route
    monkeypatch.setattr(health_route, "refresh_catalog", fake_refresh)
    monkeypatch.setenv("GEMINI_API_KEY", "fake-gem-key")
    monkeypatch.setenv("GROQ_API_KEY", "fake-groq-key")

    mark_model_cooldown(
        "gemini-4-hydrogen",
        seconds=300,
        kind="quota",
        scope="day",
        is_estimated=True,
    )

    app.dependency_overrides[auth_deps.current_user_id] = lambda: "test-user-quota"
    try:
        client = TestClient(app)

        ps = client.get("/api/system/process-status")
        assert ps.status_code == 200
        ps_data = ps.json()
        by_name = {m["name"]: m for m in ps_data["model_statuses"]}
        assert by_name["gemini-4-hydrogen"]["quota_status"]["exhausted"] is True
        assert by_name["gemini-4-hydrogen"]["quota_status"]["scope"] == "day"
        assert by_name["gemini-4-hydrogen"]["quota_status"]["is_estimated"] is True
        assert by_name["groq/openai/gpt-oss-20b"]["quota_status"] is None

        mc = client.get("/api/system/model-chain?mode=universal")
        assert mc.status_code == 200
        mc_by_name = {m["name"]: m for m in mc.json()["models"]}
        assert mc_by_name["gemini-4-hydrogen"]["quota_status"]["exhausted"] is True

        av = client.get("/api/system/models/available")
        assert av.status_code == 200
        av_by_id = {m["id"]: m for m in av.json()["models"]}
        assert av_by_id["gemini-4-hydrogen"]["quota_status"]["exhausted"] is True
        assert av_by_id["groq/openai/gpt-oss-20b"]["quota_status"] is None
    finally:
        app.dependency_overrides.pop(auth_deps.current_user_id, None)
        clear_cooldowns()


def test_stale_vanished_model_is_filtered_and_does_not_block_chain_edit(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    clear_cooldowns()
    store: dict[str, dict[str, list[dict[str, Any]]]] = {
        "test-user-stale": {
            "style": [
                {"name": "gemini-3-flash-preview", "enabled": True},
                {"name": "gemini-3.6-flash", "enabled": True},
                {"name": "openrouter/stealth/tinsel-alpha", "enabled": True},
            ]
        }
    }

    async def fake_get_all(uid: str) -> dict[str, list[dict[str, Any]]]:
        return dict(store.get(uid, {}))

    async def fake_set(
        uid: str,
        models: list[dict[str, Any]],
        brain_mode: str = "universal",
    ) -> list[dict[str, Any]]:
        store.setdefault(uid, {})[brain_mode] = list(models)
        return list(models)

    async def fake_refresh(force: bool = False) -> dict[str, ModelSpec]:
        return {
            "gemini-3-flash-preview": ModelSpec("gemini-3-flash-preview", "gemini", "gemini-3-flash-preview", "smart", True, True),
            "gemini-3.6-flash": ModelSpec("gemini-3.6-flash", "gemini", "gemini-3.6-flash", "smart", True, True),
        }

    monkeypatch.setattr(database, "get_all_user_model_chains", fake_get_all)
    monkeypatch.setattr(database, "set_user_model_chain", fake_set)
    import api.routes.health as health_route
    monkeypatch.setattr(health_route, "refresh_catalog", fake_refresh)

    app.dependency_overrides[auth_deps.current_user_id] = lambda: "test-user-stale"
    try:
        client = TestClient(app)

        # GET /api/system/model-chain та /api/system/process-status відфільтровують зниклу модель
        mc = client.get("/api/system/model-chain?mode=style")
        assert mc.status_code == 200
        assert [m["name"] for m in mc.json()["models"]] == [
            "gemini-3-flash-preview",
            "gemini-3.6-flash",
        ]

        ps = client.get("/api/system/process-status")
        assert ps.status_code == 200
        style_names = [m["name"] for m in ps.json()["modes"]["style"]["models"]]
        assert "openrouter/stealth/tinsel-alpha" not in style_names

        # Навіть якщо старий UI надіслав stale-модель разом із вимкненням gemini-3-flash-preview —
        # запит проходить (200), відкидає stale-модель і зберігає зміну!
        put_res = client.put(
            "/api/system/model-chain",
            json={
                "mode": "style",
                "models": [
                    {"name": "gemini-3-flash-preview", "enabled": False},
                    {"name": "gemini-3.6-flash", "enabled": True},
                    {"name": "openrouter/stealth/tinsel-alpha", "enabled": True},
                ],
            },
        )
        assert put_res.status_code == 200
        saved_models = put_res.json()["models"]
        assert [m["name"] for m in saved_models] == [
            "gemini-3-flash-preview",
            "gemini-3.6-flash",
        ]
        assert saved_models[0]["enabled"] is False
        assert saved_models[1]["enabled"] is True

        # Абсолютно нова вигадана модель все одно відхиляється з 422
        bad_res = client.put(
            "/api/system/model-chain",
            json={
                "mode": "style",
                "models": [
                    {"name": "gemini-3.6-flash", "enabled": True},
                    {"name": "nonexistent/fake-model", "enabled": True},
                ],
            },
        )
        assert bad_res.status_code == 422
    finally:
        app.dependency_overrides.pop(auth_deps.current_user_id, None)
        clear_cooldowns()
