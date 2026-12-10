"""Tests for UI language propagation into AI system instructions."""

import asyncio
import os
import sys
from unittest.mock import patch

ROOT_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if ROOT_DIR not in sys.path:
    sys.path.insert(0, ROOT_DIR)

import services.gemini as gemini_svc
from services.openai_compat import OpenAICompatResult


def test_build_ui_language_instruction() -> None:
    en_rule = gemini_svc.build_ui_language_instruction("en")
    assert "English" in en_rule
    assert "RESPONSE LANGUAGE" in en_rule

    uk_rule = gemini_svc.build_ui_language_instruction("uk")
    assert "українська" in uk_rule
    assert "МОВА ВІДПОВІДІ" in uk_rule

    assert gemini_svc.build_ui_language_instruction(None) == ""
    assert gemini_svc.build_ui_language_instruction("") == ""


def test_ask_ai_injects_ui_language_for_openai_compat() -> None:
    captured: dict[str, object] = {}

    async def fake_stream_openai_compat(**kwargs: object) -> OpenAICompatResult:
        captured.update(kwargs)
        return OpenAICompatResult(text="Hello! How can I help you?", finish_reason="stop")

    async def _run() -> str:
        with (
            patch.object(gemini_svc, "get_provider_api_key", return_value="test-key"),
            patch.object(gemini_svc, "stream_openai_compat", side_effect=fake_stream_openai_compat),
        ):
            return await gemini_svc.ask_ai(
                prompt_text="hy",
                history_list=[],
                file_bytes=None,
                mime_type=None,
                user_chain=["groq/openai/gpt-oss-120b"],
                ui_lang="en",
            )

    reply = asyncio.run(_run())
    assert reply == "Hello! How can I help you?"
    sys_inst = str(captured.get("system_instruction") or "")
    assert "RESPONSE LANGUAGE (CRITICAL)" in sys_inst
    assert "ALWAYS reply in English by default" in sys_inst


def test_ask_ai_injects_ui_language_into_custom_system_override() -> None:
    captured: dict[str, object] = {}

    async def fake_stream_openai_compat(**kwargs: object) -> OpenAICompatResult:
        captured.update(kwargs)
        return OpenAICompatResult(text='{"action":"clarify","reply":"Ready"}', finish_reason="stop")

    async def _run() -> str:
        with (
            patch.object(gemini_svc, "get_provider_api_key", return_value="test-key"),
            patch.object(gemini_svc, "stream_openai_compat", side_effect=fake_stream_openai_compat),
        ):
            return await gemini_svc.ask_ai(
                prompt_text="hy",
                history_list=[],
                file_bytes=None,
                mime_type=None,
                brain_mode="style",
                system_instruction_override="CUSTOM STYLE PROMPT",
                user_chain=["groq/openai/gpt-oss-120b"],
                ui_lang="en",
            )

    asyncio.run(_run())
    sys_inst = str(captured.get("system_instruction") or "")
    assert sys_inst.startswith("CUSTOM STYLE PROMPT")
    assert "RESPONSE LANGUAGE (CRITICAL)" in sys_inst
