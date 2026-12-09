"""Динамічний каталог безкоштовних моделей (Gemini, Groq, OpenRouter) та пер-режимні пресети."""

from __future__ import annotations

import asyncio
import math
import os
import re
import time
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta, timezone
from email.utils import parsedate_to_datetime
from typing import Any, Literal
from zoneinfo import ZoneInfo

import httpx

ProviderName = Literal["gemini", "groq", "openrouter"]
ModelTier = Literal["smart", "fast"]
CooldownKind = Literal["quota", "overload"]
QuotaScope = Literal["minute", "day", "unknown"]

BRAIN_MODES: tuple[str, ...] = ("universal", "style", "deck", "import")

REMOVED_LEGACY_MODELS: frozenset[str] = frozenset({
    "gemini-2.5-flash-lite",
    "gemini-flash-lite-latest",
})

MODEL_CATALOG_TTL_SEC = float(os.getenv("MODEL_CATALOG_TTL_SEC", "900"))
DISCOVERY_TIMEOUT_SEC = float(os.getenv("MODEL_DISCOVERY_TIMEOUT_SEC", "8"))

GROQ_MODELS_URL = "https://api.groq.com/openai/v1/models"
OPENROUTER_MODELS_URL = "https://openrouter.ai/api/v1/models"


@dataclass(frozen=True)
class ModelSpec:
    """Метадані однієї LLM-моделі для роутингу, фільтрації сумісності та UI."""

    id: str
    provider: ProviderName
    api_model: str
    tier: ModelTier
    supports_vision: bool = False
    supports_pdf: bool = False
    context_length: int | None = None
    max_output_tokens: int = 8192
    safe_input_tokens: int | None = None
    quota_hint: str = ""
    is_free: bool = True

    def to_dict(self, configured: bool = True) -> dict[str, Any]:
        return {
            "id": self.id,
            "name": self.id,
            "provider": self.provider,
            "api_model": self.api_model,
            "tier": self.tier,
            "supports_vision": self.supports_vision,
            "supports_pdf": self.supports_pdf,
            "context_length": self.context_length,
            "max_output_tokens": self.max_output_tokens,
            "quota_hint": self.quota_hint,
            "is_free": self.is_free,
            "configured": configured,
        }


# --- БАЗОВІ БЕЗКОШТОВНІ МОДЕЛІ (FALLBACK-КАТАЛОГ) ---

BUILTIN_GEMINI_MODELS: tuple[ModelSpec, ...] = (
    ModelSpec(
        id="gemini-4-hydrogen",
        provider="gemini",
        api_model="gemini-4-hydrogen",
        tier="smart",
        supports_vision=True,
        supports_pdf=True,
        context_length=1_000_000,
        max_output_tokens=65536,
        quota_hint="Gemini Free · Smart",
    ),
    ModelSpec(
        id="gemini-3.8-flash",
        provider="gemini",
        api_model="gemini-3.8-flash",
        tier="smart",
        supports_vision=True,
        supports_pdf=True,
        context_length=1_000_000,
        max_output_tokens=65536,
        quota_hint="Gemini Free · 250K TPM",
    ),
    ModelSpec(
        id="gemini-3.6-flash",
        provider="gemini",
        api_model="gemini-3.6-flash",
        tier="smart",
        supports_vision=True,
        supports_pdf=True,
        context_length=1_000_000,
        max_output_tokens=65536,
        quota_hint="Gemini Free · 250K TPM",
    ),
    ModelSpec(
        id="gemini-3-flash-preview",
        provider="gemini",
        api_model="gemini-3-flash-preview",
        tier="smart",
        supports_vision=True,
        supports_pdf=True,
        context_length=1_000_000,
        max_output_tokens=65536,
        quota_hint="Gemini Free · 250K TPM",
    ),
    ModelSpec(
        id="gemini-robotics-er-2-preview",
        provider="gemini",
        api_model="gemini-robotics-er-2-preview",
        tier="smart",
        supports_vision=True,
        supports_pdf=True,
        context_length=1_000_000,
        max_output_tokens=65536,
        quota_hint="Gemini Free · Preview",
    ),
    ModelSpec(
        id="gemini-3.1-flash-lite",
        provider="gemini",
        api_model="gemini-3.1-flash-lite",
        tier="fast",
        supports_vision=True,
        supports_pdf=True,
        context_length=1_000_000,
        max_output_tokens=65536,
        quota_hint="Gemini Free · 500/д",
    ),
    ModelSpec(
        id="gemini-3.5-flash-lite",
        provider="gemini",
        api_model="gemini-3.5-flash-lite",
        tier="fast",
        supports_vision=True,
        supports_pdf=True,
        context_length=1_000_000,
        max_output_tokens=65536,
        quota_hint="Gemini Free · 500/д",
    ),
    ModelSpec(
        id="gemma-4-31b-it",
        provider="gemini",
        api_model="gemma-4-31b-it",
        tier="fast",
        supports_vision=False,
        supports_pdf=False,
        context_length=128_000,
        max_output_tokens=8192,
        safe_input_tokens=10_000,
        quota_hint="Gemma Free · 16K TPM",
    ),
    ModelSpec(
        id="gemma-4-26b-a4b-it",
        provider="gemini",
        api_model="gemma-4-26b-a4b-it",
        tier="fast",
        supports_vision=False,
        supports_pdf=False,
        context_length=128_000,
        max_output_tokens=8192,
        safe_input_tokens=10_000,
        quota_hint="Gemma Free · 16K TPM",
    ),
)

BUILTIN_GROQ_MODELS: tuple[ModelSpec, ...] = (
    ModelSpec(
        id="groq/openai/gpt-oss-120b",
        provider="groq",
        api_model="openai/gpt-oss-120b",
        tier="smart",
        supports_vision=False,
        supports_pdf=False,
        context_length=131_072,
        max_output_tokens=32768,
        safe_input_tokens=7_500,
        quota_hint="Groq Free LPU · 120B",
    ),
    ModelSpec(
        id="groq/llama-3.3-70b-versatile",
        provider="groq",
        api_model="llama-3.3-70b-versatile",
        tier="smart",
        supports_vision=False,
        supports_pdf=False,
        context_length=131_072,
        max_output_tokens=32768,
        safe_input_tokens=10_000,
        quota_hint="Groq Free LPU · 70B",
    ),
    ModelSpec(
        id="groq/qwen/qwen3.8-27b",
        provider="groq",
        api_model="qwen/qwen3.8-27b",
        tier="smart",
        supports_vision=True,
        supports_pdf=False,
        context_length=131_072,
        max_output_tokens=32768,
        safe_input_tokens=10_000,
        quota_hint="Groq Free LPU · Qwen",
    ),
    ModelSpec(
        id="groq/openai/gpt-oss-20b",
        provider="groq",
        api_model="openai/gpt-oss-20b",
        tier="fast",
        supports_vision=False,
        supports_pdf=False,
        context_length=131_072,
        max_output_tokens=16384,
        safe_input_tokens=7_500,
        quota_hint="Groq Free LPU · 20B Fast",
    ),
    ModelSpec(
        id="groq/llama-3.1-8b-instant",
        provider="groq",
        api_model="llama-3.1-8b-instant",
        tier="fast",
        supports_vision=False,
        supports_pdf=False,
        context_length=131_072,
        max_output_tokens=8192,
        safe_input_tokens=5_500,
        quota_hint="Groq Free LPU · 8B Instant",
    ),
)

BUILTIN_OPENROUTER_MODELS: tuple[ModelSpec, ...] = (
    ModelSpec(
        id="openrouter/nvidia/nemotron-3-ultra-550b-a55b:free",
        provider="openrouter",
        api_model="nvidia/nemotron-3-ultra-550b-a55b:free",
        tier="smart",
        supports_vision=False,
        supports_pdf=False,
        context_length=256_000,
        max_output_tokens=16384,
        quota_hint="OpenRouter Free · Ultra",
    ),
    ModelSpec(
        id="openrouter/google/gemma-4-31b-it:free",
        provider="openrouter",
        api_model="google/gemma-4-31b-it:free",
        tier="smart",
        supports_vision=True,
        supports_pdf=False,
        context_length=128_000,
        max_output_tokens=16384,
        quota_hint="OpenRouter Free · Vision",
    ),
    ModelSpec(
        id="openrouter/openrouter/free",
        provider="openrouter",
        api_model="openrouter/free",
        tier="fast",
        supports_vision=True,
        supports_pdf=False,
        context_length=128_000,
        max_output_tokens=16384,
        quota_hint="OpenRouter Free · Auto",
    ),
)

_BUILTIN_BY_ID: dict[str, ModelSpec] = {
    spec.id: spec
    for spec in (*BUILTIN_GEMINI_MODELS, *BUILTIN_GROQ_MODELS, *BUILTIN_OPENROUTER_MODELS)
}

# --- API КЛЮЧІ ПРОВАЙДЕРІВ ---


def get_provider_api_key(provider: ProviderName) -> str:
    """Повертає API-ключ для провайдера з оточення (порожній рядок, якщо не заданий)."""
    if provider == "gemini":
        return (os.getenv("GEMINI_API_KEY") or "").strip()
    if provider == "groq":
        return (os.getenv("GROQ_API_KEY") or "").strip()
    if provider == "openrouter":
        return (os.getenv("OPENROUTER_API_KEY") or "").strip()
    return ""


def get_configured_providers() -> dict[str, bool]:
    """Словник підключених провайдерів (True, якщо заданий API-ключ)."""
    return {
        "gemini": bool(get_provider_api_key("gemini")),
        "groq": bool(get_provider_api_key("groq")),
        "openrouter": bool(get_provider_api_key("openrouter")),
    }


def has_any_provider_key() -> bool:
    """True, якщо налаштований хоча б один API-ключ (Gemini, Groq або OpenRouter)."""
    return any(get_configured_providers().values())


# --- КЛАСИФІКАЦІЯ ТА ПАРСИНГ МОДЕЛЕЙ ---

_GROQ_EXCLUDED_TOKENS = (
    "whisper",
    "tts",
    "playai",
    "guard",
    "safeguard",
    "orpheus",
    "moderation",
    "embed",
    "audio",
    "speech",
    "prompt-guard",
)

_SMART_TOKENS = (
    "ultra",
    "550b",
    "405b",
    "235b",
    "120b",
    "70b",
    "72b",
    "32b",
    "31b",
    "27b",
    "deepseek-r1",
    "deepseek-v3",
    "maverick",
    "kimi",
    "thinking",
    "hydrogen",
    "qwen3",
    "super",
    "sonnet",
    "opus",
    "gemini-3.8",
    "gemini-3.6",
    "gemini-3-flash",
    "gemini-2.5-pro",
    "gemini-2.5-flash",
)

_FAST_TOKENS = (
    "flash-lite",
    "instant",
    "8b",
    "7b",
    "9b",
    "12b",
    "14b",
    "20b",
    "26b",
    "mini",
    "nano",
    "small",
    "scout",
    "lightning",
    "openrouter/free",
)

_VISION_TOKENS = (
    "vision",
    "-vl",
    "maverick",
    "scout",
    "gemma-4",
    "qwen3.8",
    "qwen2.5-vl",
    "gemini-",
)


def detect_provider(model_id: str) -> ProviderName:
    """Визначає провайдера за ID моделі."""
    raw = (model_id or "").strip()
    lower = raw.lower()
    if lower.startswith("groq/"):
        return "groq"
    if lower.startswith("openrouter/"):
        return "openrouter"
    return "gemini"


def strip_provider_prefix(model_id: str) -> str:
    """Повертає чистий ID моделі для API провайдера (без префікса groq/ чи openrouter/)."""
    raw = (model_id or "").strip()
    lower = raw.lower()
    if lower.startswith("groq/"):
        return raw[5:]
    if lower.startswith("openrouter/"):
        return raw[11:]
    return raw


def classify_model_tier(model_id: str) -> ModelTier:
    """Автоматично визначає рівень моделі: 'smart' або 'fast'."""
    lower = (model_id or "").strip().lower()
    if lower in _BUILTIN_BY_ID:
        return _BUILTIN_BY_ID[lower].tier
    # Спочатку перевіряємо явні маркери легких/швидких моделей
    if any(tok in lower for tok in _FAST_TOKENS):
        return "fast"
    if any(tok in lower for tok in _SMART_TOKENS):
        return "smart"
    return "fast"


def infer_supports_vision(model_id: str, provider: ProviderName) -> bool:
    """Оцінює, чи підтримує модель зображення."""
    if model_id in _BUILTIN_BY_ID:
        return _BUILTIN_BY_ID[model_id].supports_vision
    lower = model_id.lower()
    if provider == "gemini":
        return not lower.startswith("gemma-")
    return any(tok in lower for tok in _VISION_TOKENS)


def is_gemma_model(model_name: str) -> bool:
    """True для моделей Gemma через Google AI Studio (16K TPM, без ThinkingConfig)."""
    return (model_name or "").strip().lower().startswith("gemma-")


def resolve_model_spec(model_id: str, catalog: dict[str, ModelSpec] | None = None) -> ModelSpec:
    """Повертає ModelSpec для будь-якого ID моделі (з каталогу або синтезований)."""
    clean_id = (model_id or "").strip()
    if catalog and clean_id in catalog:
        return catalog[clean_id]
    if clean_id in _cached_catalog:
        return _cached_catalog[clean_id]
    if clean_id in _BUILTIN_BY_ID:
        return _BUILTIN_BY_ID[clean_id]

    provider = detect_provider(clean_id)
    api_model = strip_provider_prefix(clean_id)
    tier = classify_model_tier(clean_id)
    supports_vision = infer_supports_vision(clean_id, provider)
    supports_pdf = provider == "gemini" and not is_gemma_model(clean_id)
    if provider == "gemini":
        max_out = 8192 if is_gemma_model(clean_id) else 65536
        hint = "Gemma Free · 16K TPM" if is_gemma_model(clean_id) else "Gemini Free"
    elif provider == "groq":
        max_out = 32768 if tier == "smart" else 16384
        hint = "Groq Free LPU"
    else:
        max_out = 16384
        hint = "OpenRouter Free"

    return ModelSpec(
        id=clean_id,
        provider=provider,
        api_model=api_model,
        tier=tier,
        supports_vision=supports_vision,
        supports_pdf=supports_pdf,
        max_output_tokens=max_out,
        quota_hint=hint,
    )


def _is_zero_price(value: Any) -> bool:
    """True, якщо ціна токена на OpenRouter дорівнює 0."""
    if value is None:
        return False
    if isinstance(value, (int, float)):
        return float(value) == 0.0
    text = str(value).strip()
    if not text:
        return False
    try:
        return float(text) == 0.0
    except ValueError:
        return False


def parse_groq_models_payload(payload: dict[str, Any]) -> list[ModelSpec]:
    """Парсить відповідь GET https://api.groq.com/openai/v1/models у список ModelSpec."""
    items = payload.get("data") if isinstance(payload, dict) else None
    if not isinstance(items, list):
        return []

    specs: list[ModelSpec] = []
    seen: set[str] = set()
    for item in items:
        if not isinstance(item, dict):
            continue
        if item.get("active") is False:
            continue
        raw_id = str(item.get("id") or "").strip()
        if not raw_id:
            continue
        lower = raw_id.lower()
        if any(tok in lower for tok in _GROQ_EXCLUDED_TOKENS):
            continue
        full_id = f"groq/{raw_id}"
        if full_id in seen:
            continue
        seen.add(full_id)

        ctx = item.get("context_window")
        context_length = int(ctx) if isinstance(ctx, int) and ctx > 0 else 131_072
        max_comp = item.get("max_completion_tokens")
        tier = classify_model_tier(full_id)
        max_out = (
            int(max_comp)
            if isinstance(max_comp, int) and max_comp > 0
            else (32768 if tier == "smart" else 16384)
        )
        specs.append(
            ModelSpec(
                id=full_id,
                provider="groq",
                api_model=raw_id,
                tier=tier,
                supports_vision=infer_supports_vision(full_id, "groq"),
                supports_pdf=False,
                context_length=context_length,
                max_output_tokens=min(max_out, 32768),
                quota_hint=f"Groq Free · {context_length // 1000}K ctx",
                is_free=True,
            )
        )
    return specs


def parse_openrouter_free_models_payload(payload: dict[str, Any]) -> list[ModelSpec]:
    """Парсить GET https://openrouter.ai/api/v1/models і бере ЛИШЕ безкоштовні моделі."""
    items = payload.get("data") if isinstance(payload, dict) else None
    if not isinstance(items, list):
        return []

    specs: list[ModelSpec] = []
    seen: set[str] = set()
    for item in items:
        if not isinstance(item, dict):
            continue
        raw_id = str(item.get("id") or "").strip()
        if not raw_id:
            continue

        pricing = item.get("pricing") if isinstance(item.get("pricing"), dict) else {}
        is_free_price = _is_zero_price(pricing.get("prompt")) and _is_zero_price(
            pricing.get("completion")
        )
        is_free_suffix = raw_id.endswith(":free") or raw_id == "openrouter/free"
        if not (is_free_price or is_free_suffix):
            continue
        # Додатковий захист: якщо pricing вказаний і ненульовий — суворо пропускаємо
        if pricing and (pricing.get("prompt") is not None or pricing.get("completion") is not None):
            if not is_free_price:
                continue

        # Відфільтровуємо суто аудіо/ембедінги/зображення без тексту
        arch = item.get("architecture") if isinstance(item.get("architecture"), dict) else {}
        out_mods = arch.get("output_modalities") or []
        if isinstance(out_mods, list) and out_mods and "text" not in out_mods:
            continue
        in_mods = arch.get("input_modalities") or []
        supports_vision = (
            isinstance(in_mods, list) and "image" in in_mods
        ) or infer_supports_vision(f"openrouter/{raw_id}", "openrouter")

        full_id = f"openrouter/{raw_id}"
        if full_id in seen:
            continue
        seen.add(full_id)

        ctx = item.get("context_length")
        context_length = int(ctx) if isinstance(ctx, int) and ctx > 0 else 128_000
        top_provider = item.get("top_provider") if isinstance(item.get("top_provider"), dict) else {}
        max_comp = top_provider.get("max_completion_tokens")
        max_out = int(max_comp) if isinstance(max_comp, int) and max_comp > 0 else 16384
        tier = classify_model_tier(full_id)
        specs.append(
            ModelSpec(
                id=full_id,
                provider="openrouter",
                api_model=raw_id,
                tier=tier,
                supports_vision=supports_vision,
                supports_pdf=False,
                context_length=context_length,
                max_output_tokens=min(max_out, 32768),
                quota_hint=f"OpenRouter Free · {context_length // 1000}K ctx",
                is_free=True,
            )
        )

    # Гарантуємо наявність роутера openrouter/free
    if "openrouter/openrouter/free" not in seen:
        specs.append(_BUILTIN_BY_ID["openrouter/openrouter/free"])
    return specs


# --- КЕШ КАТАЛОГУ ТА AUTO-DISCOVERY ---

_cached_catalog: dict[str, ModelSpec] = dict(_BUILTIN_BY_ID)
_last_refresh_ts: float = 0.0
_refresh_lock: asyncio.Lock | None = None


def _get_refresh_lock() -> asyncio.Lock:
    global _refresh_lock
    if _refresh_lock is None:
        _refresh_lock = asyncio.Lock()
    return _refresh_lock


def _gemini_catalog_from_env() -> list[ModelSpec]:
    """Повертає список моделей Gemini (враховуючи GEMINI_MODEL_CHAIN, якщо заданий)."""
    env_chain = (os.getenv("GEMINI_MODEL_CHAIN") or "").strip()
    if not env_chain:
        return list(BUILTIN_GEMINI_MODELS)
    specs: list[ModelSpec] = []
    seen: set[str] = set()
    for raw in env_chain.split(","):
        name = raw.strip()
        if not name or name in REMOVED_LEGACY_MODELS or name in seen:
            continue
        seen.add(name)
        specs.append(resolve_model_spec(name))
    return specs or list(BUILTIN_GEMINI_MODELS)


def get_cached_catalog(only_configured: bool = False) -> dict[str, ModelSpec]:
    """Синхронно повертає поточний кешований каталог моделей."""
    configured = get_configured_providers()
    if not only_configured:
        return dict(_cached_catalog)
    return {
        mid: spec
        for mid, spec in _cached_catalog.items()
        if configured.get(spec.provider, False)
    }


async def refresh_catalog(force: bool = False) -> dict[str, ModelSpec]:
    """Підтягує актуальні безкоштовні моделі з підключених API-ключів (з кешем TTL)."""
    global _cached_catalog, _last_refresh_ts

    now = time.monotonic()
    if not force and _last_refresh_ts > 0 and (now - _last_refresh_ts) < MODEL_CATALOG_TTL_SEC:
        return get_cached_catalog(only_configured=True)

    async with _get_refresh_lock():
        now = time.monotonic()
        if not force and _last_refresh_ts > 0 and (now - _last_refresh_ts) < MODEL_CATALOG_TTL_SEC:
            return get_cached_catalog(only_configured=True)

        configured = get_configured_providers()
        next_catalog: dict[str, ModelSpec] = {}

        # 1. Gemini (перевірені безкоштовні моделі)
        for spec in _gemini_catalog_from_env():
            next_catalog[spec.id] = spec

        # 2. Groq + OpenRouter паралельно через httpx
        async def _fetch_groq() -> list[ModelSpec]:
            api_key = get_provider_api_key("groq")
            if not api_key:
                return []
            try:
                async with httpx.AsyncClient(timeout=DISCOVERY_TIMEOUT_SEC) as http:
                    resp = await http.get(
                        GROQ_MODELS_URL,
                        headers={"Authorization": f"Bearer {api_key}"},
                    )
                    if resp.status_code == 200:
                        parsed = parse_groq_models_payload(resp.json())
                        if parsed:
                            return parsed
            except Exception:
                pass
            return list(BUILTIN_GROQ_MODELS)

        async def _fetch_openrouter() -> list[ModelSpec]:
            api_key = get_provider_api_key("openrouter")
            if not api_key:
                return []
            try:
                async with httpx.AsyncClient(timeout=DISCOVERY_TIMEOUT_SEC) as http:
                    resp = await http.get(
                        OPENROUTER_MODELS_URL,
                        headers={"Authorization": f"Bearer {api_key}"},
                    )
                    if resp.status_code == 200:
                        parsed = parse_openrouter_free_models_payload(resp.json())
                        if parsed:
                            return parsed
            except Exception:
                pass
            return list(BUILTIN_OPENROUTER_MODELS)

        groq_specs, openrouter_specs = await asyncio.gather(_fetch_groq(), _fetch_openrouter())

        # Якщо ключ не заданий — залишаємо builtin у загальному кеші для довідки,
        # але only_configured=True їх приховає
        for spec in (groq_specs if configured["groq"] else BUILTIN_GROQ_MODELS):
            next_catalog[spec.id] = spec
        for spec in (openrouter_specs if configured["openrouter"] else BUILTIN_OPENROUTER_MODELS):
            next_catalog[spec.id] = spec

        _cached_catalog = next_catalog
        _last_refresh_ts = time.monotonic()
        return get_cached_catalog(only_configured=True)


# --- БАЗОВІ ПРЕСЕТИ ПО РЕЖИМАХ ---

_SMART_PRIORITY_ORDER: tuple[str, ...] = (
    "gemini-4-hydrogen",
    "groq/openai/gpt-oss-120b",
    "openrouter/nvidia/nemotron-3-ultra-550b-a55b:free",
    "gemini-3.8-flash",
    "groq/llama-3.3-70b-versatile",
    "gemini-3.6-flash",
    "openrouter/google/gemma-4-31b-it:free",
    "gemini-3-flash-preview",
    "groq/qwen/qwen3.8-27b",
    "gemini-robotics-er-2-preview",
)

_STYLE_PRIORITY_ORDER: tuple[str, ...] = (
    "gemini-3-flash-preview",
    "gemini-3.6-flash",
    "gemini-4-hydrogen",
    "gemini-3.8-flash",
    "groq/qwen/qwen3.8-27b",
    "groq/openai/gpt-oss-120b",
    "openrouter/nvidia/nemotron-3-ultra-550b-a55b:free",
    "openrouter/google/gemma-4-31b-it:free",
    "gemini-3.1-flash-lite",
    "gemini-3.5-flash-lite",
    "gemini-robotics-er-2-preview",
)

_FAST_PRIORITY_ORDER: tuple[str, ...] = (
    "groq/openai/gpt-oss-20b",
    "groq/llama-3.1-8b-instant",
    "gemini-3.1-flash-lite",
    "gemini-3.5-flash-lite",
    "openrouter/openrouter/free",
    "gemma-4-26b-a4b-it",
    "gemma-4-31b-it",
)

_IMPORT_PRIORITY_ORDER: tuple[str, ...] = (
    "groq/openai/gpt-oss-20b",
    "gemini-3.1-flash-lite",
    "groq/llama-3.3-70b-versatile",
    "groq/llama-3.1-8b-instant",
    "gemini-3.5-flash-lite",
    "openrouter/google/gemma-4-31b-it:free",
    "openrouter/openrouter/free",
    "gemma-4-26b-a4b-it",
    "gemma-4-31b-it",
)


def _interleave_by_provider(specs: list[ModelSpec]) -> list[str]:
    """Чергує моделі різних провайдерів, щоб фолбек перемикався між API."""
    buckets: dict[str, list[str]] = {"gemini": [], "groq": [], "openrouter": []}
    for spec in specs:
        buckets[spec.provider].append(spec.id)
    result: list[str] = []
    while any(buckets.values()):
        for prov in ("gemini", "groq", "openrouter"):
            if buckets[prov]:
                result.append(buckets[prov].pop(0))
    return result


def build_default_chain_for_mode(
    brain_mode: str = "universal",
    catalog: dict[str, ModelSpec] | None = None,
    only_configured: bool = True,
) -> list[str]:
    """Будує базовий пресет ланцюжка для конкретного режиму з доступних безкоштовних моделей."""
    mode = (brain_mode or "universal").strip().lower()
    active_catalog = (
        dict(catalog)
        if catalog is not None
        else get_cached_catalog(only_configured=only_configured)
    )
    # Якщо жоден ключ не заданий (наприклад, у юніт-тестах без .env), беремо Gemini builtin
    if not active_catalog:
        active_catalog = {spec.id: spec for spec in _gemini_catalog_from_env()}

    available_ids = set(active_catalog.keys())
    smart_specs = [s for s in active_catalog.values() if s.tier == "smart"]
    fast_specs = [s for s in active_catalog.values() if s.tier == "fast"]

    ordered: list[str] = []
    seen: set[str] = set()

    def _add(mid: str) -> None:
        if mid in available_ids and mid not in seen:
            seen.add(mid)
            ordered.append(mid)

    if mode == "style":
        for mid in _STYLE_PRIORITY_ORDER:
            _add(mid)
        for mid in _interleave_by_provider([s for s in smart_specs if s.id not in seen]):
            _add(mid)
        # У режимі style уникаємо Gemma (16K TPM), але додаємо легкі не-Gemma як резерв
        for mid in _interleave_by_provider(
            [s for s in fast_specs if s.id not in seen and not is_gemma_model(s.id)]
        )[:3]:
            _add(mid)
    elif mode == "deck":
        for mid in _FAST_PRIORITY_ORDER:
            _add(mid)
        for mid in _interleave_by_provider([s for s in fast_specs if s.id not in seen]):
            _add(mid)
        # 2-3 сильні моделі в хвості як аварійний резерв
        for mid in _SMART_PRIORITY_ORDER:
            if len([m for m in ordered if active_catalog[m].tier == "smart"]) >= 3:
                break
            _add(mid)
    elif mode == "import":
        for mid in _IMPORT_PRIORITY_ORDER:
            _add(mid)
        for mid in _interleave_by_provider([s for s in fast_specs if s.id not in seen]):
            _add(mid)
        for mid in _SMART_PRIORITY_ORDER:
            if len([m for m in ordered if active_catalog[m].tier == "smart"]) >= 2:
                break
            _add(mid)
    else:
        # universal: найпотужніші безкоштовні моделі першими, легкі — резерв у хвості
        for mid in _SMART_PRIORITY_ORDER:
            _add(mid)
        for mid in _interleave_by_provider([s for s in smart_specs if s.id not in seen])[:6]:
            _add(mid)
        for mid in _FAST_PRIORITY_ORDER:
            _add(mid)
        for mid in _interleave_by_provider([s for s in fast_specs if s.id not in seen])[:3]:
            _add(mid)

    if not ordered:
        return list(available_ids)
    return ordered


# --- COOLDOWN ПІСЛЯ 429 / 503 ---

DEFAULT_COOLDOWN_SEC = float(os.getenv("MODEL_COOLDOWN_SEC", "60"))
OVERLOAD_COOLDOWN_SEC = float(os.getenv("MODEL_OVERLOAD_COOLDOWN_SEC", "25"))


@dataclass(frozen=True)
class ModelCooldownInfo:
    """Стан тимчасового блокування моделі (вичерпана квота або перевантаження)."""

    model_id: str
    kind: CooldownKind
    until_monotonic: float
    reset_at_ms: int
    scope: QuotaScope = "unknown"
    is_estimated: bool = False


_model_cooldowns: dict[str, ModelCooldownInfo] = {}

_DURATION_TOKEN_RE = re.compile(r"(\d+(?:\.\d+)?)\s*(ms|d|h|m|s)")
_RETRY_DELAY_JSON_RE = re.compile(r'"retryDelay"\s*:\s*"([^"]+)"', re.IGNORECASE)
_RETRY_DELAY_ATTR_RE = re.compile(
    r"""retryDelay['":=\s]+([0-9]+(?:\.[0-9]+)?(?:\s*(?:ms|d|h|m|s))+)""",
    re.IGNORECASE,
)
_TRY_AGAIN_RE = re.compile(
    r"(?:please\s+)?(?:retry|try\s+again)\s+(?:in|after)\s+([0-9]+(?:\.[0-9]+)?\s*(?:ms|d|h|m|s)(?:\s*[0-9]+(?:\.[0-9]+)?\s*(?:ms|d|h|m|s))*)",
    re.IGNORECASE,
)
_RETRY_WORDS_RE = re.compile(
    r"retry\s+(?:in|after)\s+(\d+(?:\.\d+)?)\s*(seconds?|secs?|minutes?|mins?|hours?|hrs?)\b",
    re.IGNORECASE,
)

_DAILY_QUOTA_KEYWORDS = (
    "perday",
    "per_day",
    "per day",
    "daily",
    "rpd",
    "free-models-per-day",
    "requests_per_day",
    "tokens_per_day",
)
_MINUTE_QUOTA_KEYWORDS = (
    "perminute",
    "per_minute",
    "per minute",
    "per-min",
    "rpm",
    "tpm",
)


def parse_duration_seconds(raw: str | None) -> float | None:
    """Парсить рядок тривалості (напр. '42s', '2m59.56s', '1h12m3s', '500ms', '30') у секунди."""
    text = (raw or "").strip().lower()
    if not text:
        return None
    try:
        numeric = float(text)
        return numeric if numeric > 0 else None
    except ValueError:
        pass

    matches = list(_DURATION_TOKEN_RE.finditer(text))
    if not matches:
        return None

    total = 0.0
    for m in matches:
        val = float(m.group(1))
        unit = m.group(2)
        if unit == "ms":
            total += val / 1000.0
        elif unit == "s":
            total += val
        elif unit == "m":
            total += val * 60.0
        elif unit == "h":
            total += val * 3600.0
        elif unit == "d":
            total += val * 86400.0
    return total if total > 0 else None


def _next_midnight_seconds(tz_name: str | None) -> float:
    """Обчислює кількість секунд до найближчої півночі у вказаному часовому поясі."""
    if tz_name and tz_name != "UTC":
        try:
            tz: Any = ZoneInfo(tz_name)
        except Exception:
            tz = timezone(timedelta(hours=-8))
    else:
        tz = UTC

    now_local = datetime.now(tz)
    next_midnight = (now_local + timedelta(days=1)).replace(
        hour=0, minute=0, second=0, microsecond=0
    )
    return max(60.0, (next_midnight - now_local).total_seconds())


def _extract_error_headers(error: Exception | None) -> dict[str, str]:
    """Дістає HTTP-заголовки з винятку (OpenAICompatError, httpx або google-genai)."""
    if error is None:
        return {}
    raw_headers = getattr(error, "headers", None)
    if not raw_headers:
        resp = getattr(error, "response", None)
        raw_headers = getattr(resp, "headers", None)
    if not raw_headers:
        return {}
    try:
        return {str(k).lower(): str(v) for k, v in dict(raw_headers).items()}
    except Exception:
        try:
            return {str(k).lower(): str(v) for k, v in raw_headers.items()}
        except Exception:
            return {}


def _parse_retry_after_header(raw: str | None) -> float | None:
    text = (raw or "").strip()
    if not text:
        return None
    try:
        sec = float(text)
        return sec if sec > 0 else None
    except ValueError:
        pass
    try:
        dt = parsedate_to_datetime(text)
        if dt.tzinfo is None:
            dt = dt.replace(tzinfo=UTC)
        diff = (dt - datetime.now(UTC)).total_seconds()
        return diff if diff > 0 else None
    except Exception:
        return None


def _parse_openrouter_reset_header(raw: str | None) -> float | None:
    text = (raw or "").strip()
    if not text:
        return None
    try:
        val = float(text)
    except ValueError:
        return parse_duration_seconds(text)
    if val <= 0:
        return None
    now_epoch = time.time()
    if val > 1e12:
        diff = (val / 1000.0) - now_epoch
        return diff if diff > 0 else None
    if val > 1e9:
        diff = val - now_epoch
        return diff if diff > 0 else None
    return val


def extract_quota_reset_info(
    provider: ProviderName,
    error: Exception | None,
    error_text: str,
) -> tuple[float, QuotaScope, bool]:
    """Визначає (seconds, scope, is_estimated) для помилки вичерпання квоти 429."""
    lower = (error_text or "").lower()
    if any(kw in lower for kw in _DAILY_QUOTA_KEYWORDS):
        scope_hint: QuotaScope = "day"
    elif any(kw in lower for kw in _MINUTE_QUOTA_KEYWORDS):
        scope_hint = "minute"
    else:
        scope_hint = "unknown"

    headers = _extract_error_headers(error)

    def _finalize(seconds: float, estimated: bool) -> tuple[float, QuotaScope, bool]:
        clamped = max(1.0, float(seconds))
        if scope_hint == "day" or clamped >= 3600.0:
            resolved_scope: QuotaScope = "day"
        elif scope_hint == "minute" or clamped < 3600.0:
            resolved_scope = "minute"
        else:
            resolved_scope = "unknown"
        return (clamped, resolved_scope, estimated)

    # 1. HTTP-заголовки провайдера
    if headers:
        retry_after = _parse_retry_after_header(headers.get("retry-after"))
        if retry_after is not None:
            return _finalize(retry_after, False)

        req_reset = parse_duration_seconds(headers.get("x-ratelimit-reset-requests"))
        tok_reset = parse_duration_seconds(headers.get("x-ratelimit-reset-tokens"))
        rem_req = headers.get("x-ratelimit-remaining-requests")
        rem_tok = headers.get("x-ratelimit-remaining-tokens")
        if rem_req == "0" and req_reset is not None:
            return _finalize(req_reset, False)
        if rem_tok == "0" and tok_reset is not None:
            return _finalize(tok_reset, False)
        candidates = [c for c in (req_reset, tok_reset) if c is not None]
        if candidates:
            return _finalize(max(candidates), False)

        or_reset = _parse_openrouter_reset_header(headers.get("x-ratelimit-reset"))
        if or_reset is not None:
            return _finalize(or_reset, False)

    # 2. Час відновлення у тексті помилки
    for regex in (_RETRY_DELAY_JSON_RE, _RETRY_DELAY_ATTR_RE, _TRY_AGAIN_RE):
        m = regex.search(error_text or "")
        if m:
            parsed = parse_duration_seconds(m.group(1))
            if parsed is not None:
                return _finalize(parsed, False)

    m_words = _RETRY_WORDS_RE.search(error_text or "")
    if m_words:
        val = float(m_words.group(1))
        unit = m_words.group(2).lower()
        mult = 3600.0 if unit.startswith("h") else (60.0 if unit.startswith("m") else 1.0)
        if val > 0:
            return _finalize(val * mult, False)

    # 3. Орієнтовний час скидання, якщо провайдер не повернув точну затримку
    if scope_hint == "day":
        tz_name = "America/Los_Angeles" if provider == "gemini" else "UTC"
        return (_next_midnight_seconds(tz_name), "day", True)

    fallback_scope: QuotaScope = scope_hint if scope_hint != "unknown" else "minute"
    return (DEFAULT_COOLDOWN_SEC, fallback_scope, True)


def get_model_cooldown(model_id: str) -> ModelCooldownInfo | None:
    """Повертає активний запис cooldown для моделі (очищуючи прострочені)."""
    info = _model_cooldowns.get(model_id)
    if info is None:
        return None
    if time.monotonic() >= info.until_monotonic:
        _model_cooldowns.pop(model_id, None)
        return None
    return info


def mark_model_cooldown(
    model_id: str,
    seconds: float | None = None,
    *,
    kind: CooldownKind = "quota",
    scope: QuotaScope = "unknown",
    is_estimated: bool = False,
) -> ModelCooldownInfo | None:
    """Тимчасово позначає модель як лімітовану (після 429 або 503)."""
    dur = DEFAULT_COOLDOWN_SEC if seconds is None else max(0.0, float(seconds))
    if dur <= 0:
        return None
    now_mono = time.monotonic()
    until_mono = now_mono + dur

    existing = get_model_cooldown(model_id)
    if existing is not None and existing.kind == "quota" and existing.until_monotonic > until_mono:
        return existing

    info = ModelCooldownInfo(
        model_id=model_id,
        kind=kind,
        until_monotonic=until_mono,
        reset_at_ms=int((time.time() + dur) * 1000),
        scope=scope,
        is_estimated=is_estimated,
    )
    _model_cooldowns[model_id] = info
    return info


def is_model_on_cooldown(model_id: str) -> bool:
    """True, якщо модель зараз на cooldown після 429 або 503."""
    return get_model_cooldown(model_id) is not None


def clear_model_cooldown(model_id: str) -> None:
    """Знімає cooldown для конкретної моделі (напр. після успішної відповіді)."""
    _model_cooldowns.pop(model_id, None)


def clear_cooldowns() -> None:
    """Очищує всі cooldown-и (корисно для тестів)."""
    _model_cooldowns.clear()


def get_model_quota_status(model_id: str) -> dict[str, Any] | None:
    """Повертає серіалізований статус вичерпаної квоти або None, якщо модель доступна."""
    info = get_model_cooldown(model_id)
    if info is None or info.kind != "quota":
        return None
    remaining_sec = max(1, math.ceil(info.until_monotonic - time.monotonic()))
    return {
        "exhausted": True,
        "reset_at": info.reset_at_ms,
        "retry_after_sec": remaining_sec,
        "scope": info.scope,
        "is_estimated": info.is_estimated,
    }


def apply_cooldown_ordering(chain: list[str]) -> list[str]:
    """Зміщує моделі на cooldown у кінець ланцюжка, зберігаючи відносний порядок."""
    fresh = [m for m in chain if not is_model_on_cooldown(m)]
    cooled = [m for m in chain if is_model_on_cooldown(m)]
    return fresh + cooled
