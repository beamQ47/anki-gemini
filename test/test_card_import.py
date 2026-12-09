"""Тести для режиму `import` (120 карток, 5/6 полів, target_style_id) та фіксу чанкінгу."""

import asyncio
import json
import os
import sys
from types import SimpleNamespace

sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..")))

from services.card_import_mode import run_import_mode
from services.card_import_parser import detect_ready_cards_hint, parse_structured_cards
from services.chunked_cards import (
    generate_cards_with_chunking_and_continuation,
    split_text_into_chunks,
)


def _build_120_cards_text() -> str:
    blocks: list[str] = []
    for i in range(1, 121):
        lines = [
            f"КАРТКА №{i}",
            f"Термін: Протокол або атака №{i} (<script> & `cmd_{i}`)",
            f"Коротка відповідь: Стисла відповідь {i} (діапазон 0.0–10.0).",
            f"Розшифрування: Перший рядок опису {i}.\nДругий рядок із формулою \\(x_{i}^2\\).",
        ]
        # У кожної 3-ї картки є 6-те опційне поле `Ключові числа` ПЕРЕД `Категорія`
        if i % 3 == 0:
            lines.append(f"Ключові числа: Порт {1000 + i}, TTL 64")
        lines.append("Категорія: Мережева безпека")
        lines.append(f"Ширше пояснення: Детальне пояснення для картки {i}.")
        blocks.append("\n".join(lines))
    return "\n---\n".join(blocks)


def test_parse_120_cards_preserves_order_and_special_chars() -> None:
    text = _build_120_cards_text()
    res = parse_structured_cards(text)

    assert res.is_confident is True
    assert len(res.cards) == 120
    # Природний порядок: Ключові числа перед Категорія, а не в самому кінці
    assert res.field_names == [
        "Термін",
        "Коротка відповідь",
        "Розшифрування",
        "Ключові числа",
        "Категорія",
        "Ширше пояснення",
    ]
    # Перевірка 1-в-1 тексту (без втрати <script>, бектіків, переносів рядків, 0.0–10.0)
    assert res.cards[0]["Термін"] == "Протокол або атака №1 (<script> & `cmd_1`)"
    assert res.cards[0]["Коротка відповідь"] == "Стисла відповідь 1 (діапазон 0.0–10.0)."
    assert "\n" in res.cards[0]["Розшифрування"]
    assert res.cards[0]["Ключові числа"] == ""
    assert res.cards[2]["Ключові числа"] == "Порт 1003, TTL 64"
    assert res.cards[42]["Термін"].startswith("Протокол або атака №43")

    hint = detect_ready_cards_hint(text)
    assert hint["looks_like_cards"] is True
    assert hint["detected_cards"] == 120


def test_import_mode_uses_target_style_without_llm() -> None:
    text = _build_120_cards_text()
    calls: list[dict] = []

    async def fake_ask(**kwargs) -> str:
        calls.append(kwargs)
        return "{}"

    monitor = SimpleNamespace(
        step_description="",
        last_finish_reason="",
        log_event=lambda *a, **kw: None,
        is_user_cancelled=lambda uid: False,
    )
    style_obj = {
        "id": "style-1",
        "name": "Cyber",
        "css": '.card { background: url("/api/style-media/bg.png"); color: #fff; }',
        "frontHtml": '<div class="wrap">{{CONTENT}}</div>',
        "backHtml": '<div class="wrap">{{CONTENT}}</div>',
    }

    res = asyncio.run(
        run_import_mode(
            message="Перенеси картки",
            file_bytes=text.encode("utf-8"),
            filename="net_sec_120.txt",
            mime_type="text/plain",
            style_obj=style_obj,
            style_name="Cyber",
            style_css=style_obj["css"],
            user_id="u1",
            ask_fn=fake_ask,
            monitor=monitor,
        )
    )

    assert len(calls) == 0
    assert len(res["cards"]) == 120
    assert res["model"]["deck_name"] == "net sec 120"
    assert res["model"]["css"] == style_obj["css"]
    tpl = res["model"]["templates"][0]
    assert '<div class="wrap">' in tpl["qfmt"]
    assert "{{#Ключові числа}}" in tpl["afmt"]
    assert "{{/Ключові числа}}" in tpl["afmt"]


def test_import_mode_single_lightweight_llm_call_for_style_only() -> None:
    text = _build_120_cards_text()
    prompts: list[str] = []

    async def fake_ask(**kwargs) -> str:
        prompts.append(kwargs["prompt_text"])
        return json.dumps(
            {
                "deck_name": "Мережева безпека 120",
                "css": ".card { background: #111827; color: #F9FAFB; }",
                "front_html": '<div class="card-shell">{{CONTENT}}</div>',
                "back_html": '<div class="card-shell">{{CONTENT}}</div>',
            },
            ensure_ascii=False,
        )

    monitor = SimpleNamespace(
        step_description="",
        last_finish_reason="",
        log_event=lambda *a, **kw: None,
        is_user_cancelled=lambda uid: False,
    )

    res = asyncio.run(
        run_import_mode(
            message="Зроби темний мінімалістичний стиль",
            file_bytes=text.encode("utf-8"),
            filename="cards.txt",
            mime_type="text/plain",
            style_obj=None,
            style_name="",
            style_css="",
            user_id="u1",
            ask_fn=fake_ask,
            monitor=monitor,
        )
    )

    assert len(prompts) == 1
    # Перевіряємо, що 120 карток НЕ передавалися в LLM
    assert "№120" not in prompts[0]
    assert len(res["cards"]) == 120
    assert res["model"]["deck_name"] == "Мережева безпека 120"
    assert "#111827" in res["model"]["css"]
    assert '<div class="card-shell">' in res["model"]["templates"][0]["qfmt"]


def test_split_text_into_chunks_never_splits_cards() -> None:
    text = _build_120_cards_text()
    chunks = split_text_into_chunks(text, max_chars=8_000)
    assert len(chunks) >= 3
    for chunk in chunks:
        # Кожен чанк має починатися з КАРТКА № і не обриватися посеред блоку
        assert chunk.lstrip().startswith("КАРТКА №")


def test_chunked_cards_per_chunk_continuation_recovers_missing_cards() -> None:
    # > 30 КБ (1 чанк із 16 картками); 1-й виклик повертає лише 4 картки і MAX_TOKENS -> дозапит у межах чанка
    padding = "Додатковий контекст лекції. " * 70
    cards_16 = "\n---\n".join(
        f"КАРТКА №{i}\nТермін: Термін {i}\nВідповідь: Відповідь {i} {padding}" for i in range(1, 17)
    )
    assert len(cards_16.encode("utf-8")) > 30 * 1024
    prompts_seen: list[str] = []

    monitor = SimpleNamespace(
        step_description="",
        last_finish_reason="",
        log_event=lambda *a, **kw: None,
        is_user_cancelled=lambda uid: False,
    )

    async def fake_ask(**kwargs) -> str:
        prompts_seen.append(kwargs["prompt_text"])
        if len(prompts_seen) == 1:
            monitor.last_finish_reason = "MAX_TOKENS"
            batch = [{"fields": {"Питання": f"Термін {i}", "Відповідь": f"Відповідь {i}"}} for i in range(1, 5)]
        else:
            monitor.last_finish_reason = "STOP"
            batch = [{"fields": {"Питання": f"Термін {i}", "Відповідь": f"Відповідь {i}"}} for i in range(5, 17)]
        return json.dumps(
            {
                "deck_name": "Тест",
                "model": {"name": "M", "fields": ["Питання", "Відповідь"], "css": "", "templates": []},
                "cards": batch,
            },
            ensure_ascii=False,
        )

    raw_json = asyncio.run(
        generate_cards_with_chunking_and_continuation(
            message="Зроби 16 карток",
            history_list=[],
            file_bytes=cards_16.encode("utf-8"),
            mime_type="text/plain",
            style_name="",
            style_css="",
            user_id="u1",
            last_cards=None,
            ask_fn=fake_ask,
            monitor=monitor,
            user_chain=[{"name": "gemini-3.1-flash-lite", "enabled": True}],
        )
    )
    # Дозапит має передати текст чанка
    assert len(prompts_seen) == 2
    assert "Термін 16" in prompts_seen[1]
    data = json.loads(raw_json)
    assert len(data["cards"]) == 16
