"""Інтеграція Telegram Stars (Bot API XTR): інвойси підписки, вебхуки та скасування."""

from __future__ import annotations

import hmac
import os
from typing import Any, Literal

import httpx

from services.payments.signing import (
    sign_compact_uid,
    verify_compact_uid,
    verify_state,
)
from services.plans import get_pro_stars_amount

TELEGRAM_SUBSCRIPTION_PERIOD_SEC = 30 * 86400  # 2592000 сек (30 днів)


def _bot_token() -> str:
    return (os.getenv("TELEGRAM_BOT_TOKEN") or "").strip()


def _webhook_secret() -> str:
    return (os.getenv("TELEGRAM_WEBHOOK_SECRET") or "").strip()


def is_telegram_stars_configured() -> bool:
    """True, якщо заданий токен Telegram-бота для створення інвойсів у Stars."""
    return bool(_bot_token())


def get_stars_amount() -> int:
    return get_pro_stars_amount()


def verify_telegram_webhook_secret(header_secret: str | None) -> bool:
    """Перевіряє заголовок X-Telegram-Bot-Api-Secret-Token у постійний час."""
    expected = _webhook_secret()
    if not expected or not header_secret:
        return False
    return hmac.compare_digest(expected, header_secret.strip())


def verify_telegram_invoice_payload(payload: str | None) -> str | None:
    """Перевіряє invoice_payload (новий компактний або legacy sign_state) і повертає user_id."""
    uid = verify_compact_uid(payload, prefix="tg1")
    if uid:
        return uid
    legacy = verify_state(payload, ignore_expiry=True)
    if legacy and legacy.get("uid"):
        return str(legacy["uid"])
    return None


def _parse_telegram_response(resp: httpx.Response, method: str) -> dict[str, Any]:
    """Безпечно розбирає відповідь Telegram Bot API без витоку токена з URL."""
    try:
        raw: Any = resp.json()
    except ValueError:
        raw = {}
    data: dict[str, Any] = raw if isinstance(raw, dict) else {}
    if resp.is_error or not data.get("ok"):
        desc = data.get("description") or resp.reason_phrase or "Невідома помилка Telegram API"
        raise ValueError(f"Telegram {method} failed ({resp.status_code}): {desc}")
    return data


async def create_stars_invoice_link(
    user_id: str,
    *,
    lang: Literal["uk", "en"] = "uk",
) -> str:
    """Створює посилання на оплату 30-денної автопідписки Pro в Telegram Stars (XTR)."""
    token = _bot_token()
    if not token:
        raise ValueError("Telegram Stars не налаштовано (відсутній TELEGRAM_BOT_TOKEN)")

    stars_amount = get_stars_amount()
    payload = sign_compact_uid(user_id, prefix="tg1")
    if lang == "en":
        title = "Anki AI Workspace Pro (30 days)"
        description = "500 AI generations per month and file uploads up to 25 MB."
        price_label = "Pro · 30 days"
    else:
        title = "Anki AI Workspace Pro (30 днів)"
        description = "500 AI-генерацій на місяць і завантаження файлів до 25 МБ."
        price_label = "Pro · 30 днів"

    body = {
        "title": title,
        "description": description,
        "payload": payload,
        "provider_token": "",
        "currency": "XTR",
        "prices": [{"label": price_label, "amount": stars_amount}],
        "subscription_period": TELEGRAM_SUBSCRIPTION_PERIOD_SEC,
    }

    url = f"https://api.telegram.org/bot{token}/createInvoiceLink"
    async with httpx.AsyncClient(timeout=15.0) as client:
        resp = await client.post(url, json=body)
        data = _parse_telegram_response(resp, "createInvoiceLink")
        result = data.get("result")
        if not result:
            raise ValueError("Telegram createInvoiceLink failed: порожнє посилання на інвойс")
        return str(result)


async def answer_pre_checkout_query(
    pre_checkout_query_id: str,
    ok: bool,
    error_message: str | None = None,
) -> None:
    """Відповідає на pre_checkout_query в Telegram Bot API."""
    token = _bot_token()
    if not token:
        return
    body: dict[str, Any] = {
        "pre_checkout_query_id": pre_checkout_query_id,
        "ok": ok,
    }
    if not ok and error_message:
        body["error_message"] = error_message

    url = f"https://api.telegram.org/bot{token}/answerPreCheckoutQuery"
    async with httpx.AsyncClient(timeout=10.0) as client:
        resp = await client.post(url, json=body)
        _parse_telegram_response(resp, "answerPreCheckoutQuery")


async def cancel_telegram_star_subscription(
    telegram_user_id: int,
    telegram_payment_charge_id: str,
) -> bool:
    """Вимикає автопродовження підписки Telegram Stars (editUserStarSubscription)."""
    token = _bot_token()
    if not token:
        raise ValueError("TELEGRAM_BOT_TOKEN не налаштовано")

    url = f"https://api.telegram.org/bot{token}/editUserStarSubscription"
    body = {
        "user_id": telegram_user_id,
        "telegram_payment_charge_id": telegram_payment_charge_id,
        "is_canceled": True,
    }
    async with httpx.AsyncClient(timeout=15.0) as client:
        resp = await client.post(url, json=body)
        data = _parse_telegram_response(resp, "editUserStarSubscription")
        return bool(data.get("ok"))
