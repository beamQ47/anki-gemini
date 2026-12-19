"""Health check, публічна конфігурація та системне керування пер-режимними ланцюгами моделей."""

import os
from typing import Any

from fastapi import APIRouter, Depends, HTTPException, Query
from fastapi.responses import FileResponse
from pydantic import BaseModel

import db as database
from api.dependencies import current_user_id
from auth import supabase_url
from services.gemini import MODEL_CHAIN
from services.model_catalog import (
    BRAIN_MODES,
    REMOVED_LEGACY_MODELS,
    build_default_chain_for_mode,
    get_cached_catalog,
    get_configured_providers,
    get_model_quota_status,
    refresh_catalog,
    resolve_model_spec,
)
from services.process_monitor import get_monitor
from services.style_media import resolve_style_media_path

router = APIRouter()


class ModelChainItem(BaseModel):
    name: str
    enabled: bool = True


class UpdateModelChainBody(BaseModel):
    models: list[ModelChainItem | str]
    mode: str = "universal"


def _validate_mode(mode: str) -> str:
    clean = (mode or "universal").strip().lower()
    if clean not in BRAIN_MODES:
        raise HTTPException(
            status_code=422,
            detail=f"Невідомий режим: {mode}. Допустимі: {', '.join(BRAIN_MODES)}",
        )
    return clean


def _enrich_entry(name: str, enabled: bool) -> dict[str, Any]:
    spec = resolve_model_spec(name)
    configured = get_configured_providers().get(spec.provider, False)
    return {
        "name": name,
        "enabled": enabled,
        "provider": spec.provider,
        "tier": spec.tier,
        "quota_hint": spec.quota_hint,
        "supports_vision": spec.supports_vision,
        "supports_pdf": spec.supports_pdf,
        "configured": configured,
        "quota_status": get_model_quota_status(name),
    }


def _valid_model_ids(catalog: dict[str, Any] | None = None) -> set[str]:
    """Множина всіх відомих валідних ID моделей (кешований/актуальний каталог + MODEL_CHAIN)."""
    valid = set(get_cached_catalog(only_configured=False).keys()) | set(MODEL_CHAIN)
    if catalog:
        valid |= set(catalog.keys())
    return valid


def _normalize_mode_models(
    raw: list[dict[str, Any]] | None,
    brain_mode: str,
    valid_ids: set[str] | None = None,
) -> tuple[list[dict[str, Any]], bool, list[str]]:
    """Повертає (models, is_custom, default_chain) для конкретного режиму."""
    default_chain = build_default_chain_for_mode(brain_mode, only_configured=True)
    if not raw:
        return ([_enrich_entry(m, True) for m in default_chain], False, default_chain)

    seen: set[str] = set()
    result: list[dict[str, Any]] = []
    for item in raw:
        if isinstance(item, dict):
            name = str(item.get("name") or "").strip()
            enabled = bool(item.get("enabled", True))
        elif isinstance(item, str):
            name = item.strip()
            enabled = True
        else:
            continue
        if not name or name in REMOVED_LEGACY_MODELS or name in seen:
            continue
        if valid_ids and name not in valid_ids:
            continue
        seen.add(name)
        result.append(_enrich_entry(name, enabled))

    if not result:
        return ([_enrich_entry(m, True) for m in default_chain], False, default_chain)
    if not any(m["enabled"] for m in result):
        result[0]["enabled"] = True
    return (result, True, default_chain)


def _build_all_modes_payload(
    all_chains: dict[str, list[dict[str, Any]]],
    valid_ids: set[str] | None = None,
) -> dict[str, dict[str, Any]]:
    modes_payload: dict[str, dict[str, Any]] = {}
    for m in BRAIN_MODES:
        models, is_custom, default_chain = _normalize_mode_models(
            all_chains.get(m),
            m,
            valid_ids=valid_ids,
        )
        modes_payload[m] = {
            "models": models,
            "is_custom": is_custom,
            "default_chain": default_chain,
        }
    return modes_payload


@router.api_route("/health", methods=["GET", "HEAD"], include_in_schema=False)
@router.api_route("/api/health", methods=["GET", "HEAD"])
def health() -> dict[str, str]:
    return {"status": "ok", "message": "Anki AI Workspace API is running"}


@router.get("/api/config")
def public_config() -> dict[str, Any]:
    """Публічні параметри Supabase для форми входу."""
    return {
        "supabaseUrl": supabase_url(),
        "supabaseAnonKey": os.getenv("SUPABASE_ANON_KEY", ""),
        "authRequired": True,
    }


@router.get("/api/style-media/{filename}")
def get_style_media(filename: str) -> FileResponse:
    """Віддає локально згенеровані фонові зображення стилів."""
    path = resolve_style_media_path(filename)
    if not path:
        raise HTTPException(status_code=404, detail="Медіафайл стилю не знайдено")
    return FileResponse(path)


@router.get("/api/system/models/available")
async def get_available_models_endpoint(
    refresh: bool = Query(default=False),
    user_id: str = Depends(current_user_id),
) -> dict[str, Any]:
    """Повертає актуальний каталог безкоштовних моделей із підключених API-ключів."""
    del user_id
    catalog = await refresh_catalog(force=refresh)
    providers = get_configured_providers()
    models_list = [
        {**spec.to_dict(configured=True), "quota_status": get_model_quota_status(spec.id)}
        for spec in catalog.values()
    ]
    # Сортуємо: smart спочатку, далі по провайдеру і назві
    provider_order = {"gemini": 0, "groq": 1, "openrouter": 2}
    tier_order = {"smart": 0, "fast": 1}
    models_list.sort(
        key=lambda m: (
            tier_order.get(m["tier"], 2),
            provider_order.get(m["provider"], 3),
            m["id"],
        )
    )
    presets = {
        mode: build_default_chain_for_mode(mode, catalog=catalog, only_configured=True)
        for mode in BRAIN_MODES
    }
    return {
        "providers": providers,
        "models": models_list,
        "presets": presets,
    }


@router.get("/api/system/model-chain")
async def get_model_chain_endpoint(
    mode: str = Query(default="universal"),
    user_id: str = Depends(current_user_id),
) -> dict[str, Any]:
    """Повертає ланцюжок моделей для обраного режиму та всіх 4 режимів."""
    clean_mode = _validate_mode(mode)
    catalog = await refresh_catalog(force=False)
    valid_ids = _valid_model_ids(catalog)
    all_chains = await database.get_all_user_model_chains(user_id)
    modes_payload = _build_all_modes_payload(all_chains, valid_ids=valid_ids)
    active = modes_payload[clean_mode]
    return {
        "mode": clean_mode,
        "models": active["models"],
        "is_custom": active["is_custom"],
        "default_chain": active["default_chain"],
        "modes": modes_payload,
        "providers": get_configured_providers(),
    }


@router.put("/api/system/model-chain")
async def put_model_chain_endpoint(
    body: UpdateModelChainBody,
    user_id: str = Depends(current_user_id),
) -> dict[str, Any]:
    """Зберігає кастомний склад, порядок та активність моделей користувача для конкретного режиму."""
    clean_mode = _validate_mode(body.mode)
    catalog = await refresh_catalog(force=False)
    valid_set = _valid_model_ids(catalog)

    existing_chains = await database.get_all_user_model_chains(user_id)
    existing_names: set[str] = set()
    for entry in existing_chains.get(clean_mode) or []:
        if isinstance(entry, dict):
            raw_name = str(entry.get("name") or "").strip()
        elif isinstance(entry, str):
            raw_name = entry.strip()
        else:
            raw_name = ""
        if raw_name:
            existing_names.add(raw_name)

    seen: set[str] = set()
    normalized: list[dict[str, Any]] = []

    for item in body.models:
        if isinstance(item, str):
            name = item.strip()
            enabled = True
        else:
            name = item.name.strip()
            enabled = bool(item.enabled)

        if not name or name not in valid_set:
            if name and name in existing_names:
                continue
            raise HTTPException(status_code=422, detail=f"Невідома модель: {name}")
        if name in seen:
            raise HTTPException(status_code=422, detail=f"Дублікат моделі в ланцюгу: {name}")
        seen.add(name)
        normalized.append({"name": name, "enabled": enabled})

    if not normalized or not any(m["enabled"] for m in normalized):
        raise HTTPException(status_code=422, detail="Хоча б одна модель у ланцюгу має бути увімкнена")

    await database.set_user_model_chain(user_id, normalized, brain_mode=clean_mode)
    all_chains = await database.get_all_user_model_chains(user_id)
    modes_payload = _build_all_modes_payload(all_chains, valid_ids=valid_set)
    active = modes_payload[clean_mode]

    monitor = get_monitor()
    current_mon_mode = str(monitor._monitor.get("brain_mode", "universal"))
    if not monitor.is_generating and current_mon_mode == clean_mode:
        enabled_names = [m["name"] for m in active["models"] if m["enabled"]]
        monitor.init_model_run(enabled_names, brain_mode=clean_mode)
        monitor.log_event(f"Оновлено ланцюжок моделей ({clean_mode})", level="info")

    return {
        "mode": clean_mode,
        "models": active["models"],
        "is_custom": True,
        "default_chain": active["default_chain"],
        "modes": modes_payload,
        "providers": get_configured_providers(),
    }


@router.delete("/api/system/model-chain")
async def delete_model_chain_endpoint(
    mode: str | None = Query(default=None),
    user_id: str = Depends(current_user_id),
) -> dict[str, Any]:
    """Скидає кастомний ланцюжок обраного режиму (або всіх режимів) на базовий пресет."""
    clean_mode = _validate_mode(mode) if mode else None
    await database.delete_user_model_chain(user_id, brain_mode=clean_mode)
    all_chains = await database.get_all_user_model_chains(user_id)
    modes_payload = _build_all_modes_payload(all_chains, valid_ids=_valid_model_ids())

    target_mode = clean_mode or "universal"
    active = modes_payload[target_mode]

    monitor = get_monitor()
    current_mon_mode = str(monitor._monitor.get("brain_mode", "universal"))
    if not monitor.is_generating and (clean_mode is None or current_mon_mode == clean_mode):
        monitor.init_model_run(
            list(modes_payload[current_mon_mode]["default_chain"]),
            brain_mode=current_mon_mode,
        )
        monitor.log_event(
            f"Ланцюжок моделей ({clean_mode or 'усі режими'}) скинуто на базовий пресет",
            level="info",
        )

    return {
        "mode": target_mode,
        "models": active["models"],
        "is_custom": active["is_custom"],
        "default_chain": active["default_chain"],
        "modes": modes_payload,
        "providers": get_configured_providers(),
    }


@router.get("/api/system/process-status")
async def process_status(caller_id: str = Depends(current_user_id)) -> dict[str, Any]:
    """Поточний стан процесів та ланцюжка моделей для випадаючого монітора."""
    monitor = get_monitor()
    status = monitor.get_status(caller_id)
    active_mode = str(status.get("brain_mode") or "universal").strip().lower()
    if active_mode not in BRAIN_MODES:
        active_mode = "universal"

    all_chains: dict[str, list[dict[str, Any]]] = {}
    try:
        all_chains = await database.get_all_user_model_chains(caller_id)
    except Exception:
        all_chains = {}

    valid_ids = _valid_model_ids()
    user_models, is_custom, _ = _normalize_mode_models(
        all_chains.get(active_mode),
        active_mode,
        valid_ids=valid_ids,
    )
    status["is_custom_chain"] = is_custom
    status["user_models"] = user_models
    status["providers"] = get_configured_providers()
    status["modes"] = _build_all_modes_payload(all_chains, valid_ids=valid_ids)

    # Додаємо метадані провайдера/тіру та актуальний статус квоти до model_statuses
    enriched_statuses: list[dict[str, Any]] = []
    for ms in status.get("model_statuses", []):
        entry = dict(ms)
        model_name = str(entry.get("name") or "")
        spec = resolve_model_spec(model_name)
        entry["provider"] = spec.provider
        entry["tier"] = spec.tier
        entry["quota_hint"] = spec.quota_hint
        entry["quota_status"] = get_model_quota_status(model_name)
        enriched_statuses.append(entry)
    status["model_statuses"] = enriched_statuses

    if not status.get("is_generating"):
        by_name = {m.get("name"): m for m in enriched_statuses}
        ordered_chain = [m["name"] for m in user_models if m["enabled"]]
        ordered_statuses: list[dict[str, Any]] = []
        for m in user_models:
            quota_status = m.get("quota_status")
            if not m["enabled"]:
                ordered_statuses.append({
                    "name": m["name"],
                    "state": "skipped",
                    "reason": "Вимкнено користувачем",
                    "latency_ms": None,
                    "elapsed_ms": 0,
                    "provider": m["provider"],
                    "tier": m["tier"],
                    "quota_hint": m["quota_hint"],
                    "quota_status": quota_status,
                })
            else:
                existing = by_name.get(m["name"])
                if existing:
                    normalized_entry = dict(existing)
                    if normalized_entry.get("state") == "active":
                        normalized_entry["state"] = "ready"
                    normalized_entry["elapsed_ms"] = 0
                    normalized_entry["quota_status"] = quota_status
                    ordered_statuses.append(normalized_entry)
                else:
                    ordered_statuses.append({
                        "name": m["name"],
                        "state": "ready",
                        "reason": None,
                        "latency_ms": None,
                        "elapsed_ms": 0,
                        "provider": m["provider"],
                        "tier": m["tier"],
                        "quota_hint": m["quota_hint"],
                        "quota_status": quota_status,
                    })
        status["model_chain"] = ordered_chain
        status["model_statuses"] = ordered_statuses
        if ordered_chain:
            status["active_model"] = ordered_chain[0]

    return status
