"""Асинхронний OpenAI-сумісний SSE-клієнт для Groq та OpenRouter на базі httpx."""

from __future__ import annotations

import asyncio
import base64
import json
import os
import time
from collections.abc import Callable
from dataclasses import dataclass
from typing import Any, Literal

import httpx

OpenAIProvider = Literal["groq", "openrouter"]

GROQ_CHAT_URL = "https://api.groq.com/openai/v1/chat/completions"
OPENROUTER_CHAT_URL = "https://openrouter.ai/api/v1/chat/completions"


@dataclass
class OpenAICompatResult:
    """Нормалізований результат відповіді OpenAI-сумісного провайдера."""

    text: str
    thoughts: str = ""
    finish_reason: str = ""
    prompt_tokens: int = 0
    completion_tokens: int = 0


class OpenAICompatError(Exception):
    """Помилка HTTP/API від Groq або OpenRouter з кодом статусу для класифікації."""

    def __init__(
        self,
        provider: str,
        status_code: int | None,
        message: str,
        *,
        headers: dict[str, str] | None = None,
    ):
        self.provider = provider
        self.status_code = status_code
        self.code = status_code
        self.message = message
        self.headers: dict[str, str] = (
            {str(k).lower(): str(v) for k, v in headers.items()} if headers else {}
        )
        prefix = f"{status_code} " if status_code is not None else ""
        super().__init__(f"{prefix}{message}")


class OpenAICompatTimeoutError(asyncio.TimeoutError):
    """Таймаут стріму зі збереженими частковими роздумами й текстом для Zero-Cost Rescue / Handoff."""

    def __init__(
        self,
        reason: str,
        *,
        partial_text: str = "",
        partial_thoughts: str = "",
    ):
        self.reason = reason
        self.partial_text = partial_text
        self.partial_thoughts = partial_thoughts
        super().__init__(reason)


def normalize_openai_finish_reason(raw: str | None) -> str:
    """Приводить finish_reason OpenAI-формату до внутрішніх значень ('MAX_TOKENS', 'STOP')."""
    val = (raw or "").strip().lower()
    if val in ("length", "max_tokens"):
        return "MAX_TOKENS"
    if val in ("stop", "end_turn"):
        return "STOP"
    if val:
        return val.upper()
    return ""


def _build_messages(
    system_instruction: str,
    user_text: str,
    file_bytes: bytes | None = None,
    mime_type: str | None = None,
) -> list[dict[str, Any]]:
    messages: list[dict[str, Any]] = []
    if (system_instruction or "").strip():
        messages.append({"role": "system", "content": system_instruction})

    if file_bytes and mime_type and mime_type.startswith("image/"):
        b64 = base64.b64encode(file_bytes).decode("ascii")
        messages.append(
            {
                "role": "user",
                "content": [
                    {"type": "text", "text": user_text},
                    {
                        "type": "image_url",
                        "image_url": {"url": f"data:{mime_type};base64,{b64}"},
                    },
                ],
            }
        )
    else:
        messages.append({"role": "user", "content": user_text})
    return messages


def _split_think_tags(raw_text: str) -> tuple[str, str]:
    """Якщо модель повернула <think>...</think> всередині content, відокремлює думки від відповіді."""
    if "<think>" not in raw_text or "</think>" not in raw_text:
        return raw_text, ""
    thoughts_parts: list[str] = []
    rest = raw_text
    while "<think>" in rest and "</think>" in rest:
        start = rest.find("<think>")
        end = rest.find("</think>", start)
        if end == -1:
            break
        thoughts_parts.append(rest[start + len("<think>") : end].strip())
        rest = rest[:start] + rest[end + len("</think>") :]
    return rest.strip(), "\n".join(p for p in thoughts_parts if p).strip()


def _extract_error_message(status_code: int, body_text: str) -> str:
    text = (body_text or "").strip()
    if text:
        try:
            parsed = json.loads(text)
            if isinstance(parsed, dict):
                err = parsed.get("error")
                if isinstance(err, dict):
                    msg = err.get("message") or err.get("code") or text
                    return str(msg)
                if err:
                    return str(err)
        except Exception:
            pass
    return text or f"HTTP {status_code}"


def _build_headers(provider: OpenAIProvider, api_key: str) -> dict[str, str]:
    headers = {
        "Authorization": f"Bearer {api_key}",
        "Content-Type": "application/json",
    }
    if provider == "openrouter":
        headers["HTTP-Referer"] = (
            os.getenv("OPENROUTER_SITE_URL") or "https://anki-ai-workspace.onrender.com"
        ).strip()
        headers["X-Title"] = (
            os.getenv("OPENROUTER_APP_NAME") or "Anki AI Workspace"
        ).strip()
    return headers


def _endpoint_for(provider: OpenAIProvider) -> str:
    return GROQ_CHAT_URL if provider == "groq" else OPENROUTER_CHAT_URL


async def stream_openai_compat(
    *,
    provider: OpenAIProvider,
    api_key: str,
    api_model: str,
    system_instruction: str,
    user_text: str,
    max_tokens: int = 8192,
    file_bytes: bytes | None = None,
    mime_type: str | None = None,
    first_byte_timeout: float = 18.0,
    idle_chunk_timeout: float = 20.0,
    attempt_timeout: float = 120.0,
    reasoning_effort: str | None = None,
    is_cancelled: Callable[[], bool] | None = None,
    on_thoughts: Callable[[str], None] | None = None,
    http_client: httpx.AsyncClient | None = None,
) -> OpenAICompatResult:
    """Виконує потоковий (SSE) запит до Groq або OpenRouter і повертає OpenAICompatResult."""
    url = _endpoint_for(provider)
    headers = _build_headers(provider, api_key)
    payload: dict[str, Any] = {
        "model": api_model,
        "messages": _build_messages(system_instruction, user_text, file_bytes, mime_type),
        "max_tokens": max(256, int(max_tokens)),
        "stream": True,
    }
    if provider == "openrouter":
        payload["stream_options"] = {"include_usage": True}
        if reasoning_effort == "none":
            payload["reasoning"] = {"exclude": True}
        elif reasoning_effort:
            payload["reasoning"] = {"effort": reasoning_effort}

    started = time.perf_counter()
    text_buf: list[str] = []
    thoughts_buf: list[str] = []
    finish_reason = ""
    prompt_tokens = 0
    completion_tokens = 0
    got_first_chunk = False

    def _check_cancel() -> None:
        if is_cancelled and is_cancelled():
            raise asyncio.CancelledError("Генерацію скасовано користувачем")

    def _raise_timeout(reason: str) -> None:
        raise OpenAICompatTimeoutError(
            reason,
            partial_text="".join(text_buf).strip(),
            partial_thoughts="".join(thoughts_buf).strip(),
        )

    async def _run(client: httpx.AsyncClient) -> OpenAICompatResult:
        nonlocal finish_reason, prompt_tokens, completion_tokens, got_first_chunk

        _check_cancel()
        async with client.stream("POST", url, headers=headers, json=payload) as resp:
            if resp.status_code >= 400:
                body_bytes = await resp.aread()
                msg = _extract_error_message(
                    resp.status_code, body_bytes.decode("utf-8", errors="replace")
                )
                err_headers = {k.lower(): v for k, v in resp.headers.items()}
                raise OpenAICompatError(provider, resp.status_code, msg, headers=err_headers)

            lines_iter = resp.aiter_lines().__aiter__()
            while True:
                _check_cancel()
                elapsed = time.perf_counter() - started
                remaining = attempt_timeout - elapsed
                if remaining <= 0:
                    _raise_timeout("attempt_timeout")

                # Поки чанки йдуть — не вбиваємо живу модель; обриваємо лише при реальній тиші
                chunk_timeout = min(
                    first_byte_timeout if not got_first_chunk else idle_chunk_timeout,
                    remaining,
                )
                try:
                    raw_line = await asyncio.wait_for(lines_iter.__anext__(), timeout=chunk_timeout)
                except StopAsyncIteration:
                    break
                except asyncio.TimeoutError:
                    if not got_first_chunk:
                        _raise_timeout("first_byte_timeout")
                    if remaining <= idle_chunk_timeout:
                        _raise_timeout("attempt_timeout")
                    _raise_timeout("idle_chunk_timeout")

                line = raw_line.strip()
                if not line or line.startswith(":"):
                    continue
                if not line.startswith("data:"):
                    continue
                data_str = line[5:].strip()
                if data_str == "[DONE]":
                    break

                try:
                    event = json.loads(data_str)
                except json.JSONDecodeError:
                    continue

                if not isinstance(event, dict):
                    continue
                if "error" in event and isinstance(event["error"], dict):
                    err_obj = event["error"]
                    code = err_obj.get("code")
                    status_int = int(code) if isinstance(code, int) else 500
                    raise OpenAICompatError(
                        provider, status_int, str(err_obj.get("message") or err_obj)
                    )

                got_first_chunk = True

                usage = event.get("usage")
                if isinstance(usage, dict):
                    pt = usage.get("prompt_tokens")
                    ct = usage.get("completion_tokens")
                    if isinstance(pt, int):
                        prompt_tokens = pt
                    if isinstance(ct, int):
                        completion_tokens = ct

                choices = event.get("choices") or []
                for choice in choices:
                    if not isinstance(choice, dict):
                        continue
                    fr = choice.get("finish_reason")
                    if fr:
                        finish_reason = normalize_openai_finish_reason(str(fr))
                    delta = choice.get("delta") or {}
                    if not isinstance(delta, dict):
                        continue

                    reasoning = delta.get("reasoning") or delta.get("reasoning_content")
                    if isinstance(reasoning, str) and reasoning:
                        thoughts_buf.append(reasoning)
                        if on_thoughts:
                            on_thoughts("".join(thoughts_buf).strip())

                    content = delta.get("content")
                    if isinstance(content, str) and content:
                        text_buf.append(content)

        raw_text = "".join(text_buf)
        thoughts_text = "".join(thoughts_buf).strip()
        if not thoughts_text and "<think>" in raw_text:
            clean_text, extracted_thoughts = _split_think_tags(raw_text)
            if extracted_thoughts:
                raw_text = clean_text
                thoughts_text = extracted_thoughts

        return OpenAICompatResult(
            text=raw_text,
            thoughts=thoughts_text,
            finish_reason=finish_reason,
            prompt_tokens=prompt_tokens,
            completion_tokens=completion_tokens,
        )

    if http_client is not None:
        return await _run(http_client)

    timeout_cfg = httpx.Timeout(
        connect=min(15.0, first_byte_timeout),
        read=attempt_timeout,
        write=30.0,
        pool=15.0,
    )
    async with httpx.AsyncClient(timeout=timeout_cfg) as client:
        return await _run(client)
