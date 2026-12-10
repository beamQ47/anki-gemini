"""Ендпоїнти підписок Free / Pro, оплати через Patreon API та Telegram Stars."""

from __future__ import annotations

import os
from typing import Annotated, Any, Literal

from fastapi import APIRouter, Depends, Header, HTTPException, Request
from fastapi.responses import RedirectResponse
from pydantic import BaseModel

from api.dependencies import current_user_id
from services import billing as billing_service
from services.payments.patreon import (
    build_patreon_oauth_url,
    get_patreon_campaign_url,
    is_patreon_configured,
)
from services.payments.telegram_stars import (
    create_stars_invoice_link,
    get_stars_amount,
    is_telegram_stars_configured,
)

router = APIRouter()


class PatreonCheckoutRequest(BaseModel):
    billingCycle: Literal["monthly", "yearly"] = "monthly"


class TelegramCheckoutRequest(BaseModel):
    lang: Literal["uk", "en"] = "uk"


def _frontend_redirect_base() -> str:
    base = (os.getenv("FRONTEND_APP_URL") or "/").strip()
    return base.rstrip("/") or "/"


@router.get("/api/billing/status")
async def get_billing_status_endpoint(
    user_id: str = Depends(current_user_id),
) -> dict[str, Any]:
    """Поточний тариф, використані генерації, ліміти та доступні методи оплати."""
    return await billing_service.get_billing_status(user_id)


@router.post("/api/billing/checkout/patreon")
async def create_patreon_checkout_endpoint(
    body: PatreonCheckoutRequest | None = None,
    user_id: str = Depends(current_user_id),
) -> dict[str, Any]:
    """Повертає Patreon OAuth URL для зв'язування акаунта й перевірки/активації Pro."""
    if not is_patreon_configured():
        raise HTTPException(
            status_code=503,
            detail="Patreon API не налаштовано на сервері (PATREON_CLIENT_ID / PATREON_CLIENT_SECRET / PATREON_REDIRECT_URI).",
        )
    cycle = body.billingCycle if body else "monthly"
    oauth_url = build_patreon_oauth_url(user_id, billing_cycle=cycle)
    return {
        "url": oauth_url,
        "mode": "oauth",
        "campaignUrl": get_patreon_campaign_url() or None,
    }


@router.get("/api/billing/patreon/callback")
async def patreon_oauth_callback_endpoint(
    code: str | None = None,
    state: str | None = None,
    error: str | None = None,
) -> RedirectResponse:
    """Обробляє OAuth2 callback від Patreon і редіректить назад у застосунок."""
    base = _frontend_redirect_base()
    sep = "&" if "?" in base else "?"
    if error or not code or not state:
        return RedirectResponse(url=f"{base}{sep}billing=patreon_error", status_code=302)

    try:
        res = await billing_service.complete_patreon_oauth(code=code, state_token=state)
        flag = "patreon_ok" if res.get("activated") else "patreon_linked"
        return RedirectResponse(url=f"{base}{sep}billing={flag}", status_code=302)
    except Exception:
        return RedirectResponse(url=f"{base}{sep}billing=patreon_error", status_code=302)


@router.post("/api/billing/patreon/sync")
async def sync_patreon_endpoint(
    user_id: str = Depends(current_user_id),
) -> dict[str, Any]:
    """Оновлює статус підписки Patreon або повертає OAuth URL для прив'язки."""
    return await billing_service.sync_patreon_for_user(user_id)


@router.post("/api/billing/checkout/telegram")
async def create_telegram_checkout_endpoint(
    body: TelegramCheckoutRequest | None = None,
    user_id: str = Depends(current_user_id),
) -> dict[str, Any]:
    """Створює інвойс-посилання Telegram Stars (250 XTR / 30 днів автопродовження)."""
    if not is_telegram_stars_configured():
        raise HTTPException(
            status_code=503,
            detail="Telegram Stars не налаштовано на сервері (відсутній TELEGRAM_BOT_TOKEN).",
        )
    lang: Literal["uk", "en"] = body.lang if body else "uk"
    try:
        invoice_url = await create_stars_invoice_link(user_id, lang=lang)
    except Exception as exc:
        raise HTTPException(status_code=502, detail=f"Не вдалося створити інвойс Telegram Stars: {exc}") from exc

    return {
        "invoiceUrl": invoice_url,
        "starsAmount": get_stars_amount(),
        "periodDays": 30,
    }


@router.post("/api/billing/cancel")
async def cancel_subscription_endpoint(
    user_id: str = Depends(current_user_id),
) -> dict[str, Any]:
    """Скасовує автопродовження Telegram Stars або повертає посилання на Patreon."""
    return await billing_service.cancel_user_subscription(user_id)


@router.post("/api/billing/webhooks/patreon")
async def patreon_webhook_endpoint(
    request: Request,
    x_patreon_event: Annotated[str | None, Header()] = None,
    x_patreon_signature: Annotated[str | None, Header()] = None,
    x_patreon_event_id: Annotated[str | None, Header()] = None,
) -> dict[str, Any]:
    """Приймає вебхуки Patreon (members:pledge:create / update / delete)."""
    raw_body = await request.body()
    return await billing_service.handle_patreon_webhook(
        event_name=x_patreon_event or "",
        raw_body=raw_body,
        signature=x_patreon_signature,
        event_id_header=x_patreon_event_id,
    )


@router.post("/api/billing/webhooks/telegram")
async def telegram_webhook_endpoint(
    request: Request,
    x_telegram_bot_api_secret_token: Annotated[str | None, Header()] = None,
) -> dict[str, Any]:
    """Приймає оновлення Telegram Bot API для оплат у Stars."""
    try:
        update = await request.json()
    except Exception as exc:
        raise HTTPException(status_code=400, detail="Некоректний JSON Telegram webhook") from exc
    if not isinstance(update, dict):
        raise HTTPException(status_code=400, detail="Некоректний формат оновлення Telegram")
    return await billing_service.handle_telegram_webhook(
        update=update,
        secret_header=x_telegram_bot_api_secret_token,
    )
