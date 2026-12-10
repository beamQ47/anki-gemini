"""Бізнес-логіка підписок Free / Pro, квот генерацій та обробка платіжних подій."""

from __future__ import annotations

import contextlib
import json
from datetime import UTC, datetime, timedelta
from typing import Any

import asyncpg
from fastapi import HTTPException

import db as database
from services import telegram_bot
from services.payments.patreon import (
    PATREON_MANAGE_MEMBERSHIPS_URL,
    build_patreon_oauth_url,
    exchange_code_for_token,
    extract_pro_entitlement,
    fetch_campaign_member_by_user,
    fetch_patreon_identity,
    get_patreon_campaign_url,
    is_patreon_configured,
    parse_patreon_webhook,
    verify_patreon_webhook_signature,
)
from services.payments.signing import verify_state
from services.payments.telegram_stars import (
    TELEGRAM_SUBSCRIPTION_PERIOD_SEC,
    answer_pre_checkout_query,
    cancel_telegram_star_subscription,
    get_stars_amount,
    is_telegram_stars_configured,
    verify_telegram_invoice_payload,
    verify_telegram_webhook_secret,
)
from services.plans import (
    PLANS,
    PRO_GRACE_PERIOD_DAYS,
    PlanLimits,
    compute_usage_period,
    get_plan_limits,
)


def _ensure_utc(dt: datetime | None) -> datetime | None:
    if dt is None:
        return None
    if dt.tzinfo is None:
        return dt.replace(tzinfo=UTC)
    return dt.astimezone(UTC)


def _iso_or_none(dt: datetime | None) -> str | None:
    utc_dt = _ensure_utc(dt)
    return utc_dt.isoformat() if utc_dt is not None else None


def _default_free_subscription(user_id: str) -> dict[str, Any]:
    return {
        "userId": user_id,
        "plan": "free",
        "status": "active",
        "billingCycle": None,
        "provider": None,
        "providerCustomerId": None,
        "providerSubscriptionId": None,
        "currentPeriodStart": None,
        "currentPeriodEnd": None,
        "cancelAtPeriodEnd": False,
    }


async def get_effective_subscription(
    user_id: str,
    now: datetime | None = None,
) -> dict[str, Any]:
    """Повертає актуальну підписку з авто-переходом простроченого Pro на Free."""
    if not database.is_db_configured():
        return _default_free_subscription(user_id)

    try:
        sub = await database.get_subscription(user_id)
    except (asyncpg.UndefinedTableError, asyncpg.PostgresConnectionError, OSError):
        return _default_free_subscription(user_id)
    if not sub:
        return _default_free_subscription(user_id)

    if sub.get("plan") != "pro":
        return sub

    status = str(sub.get("status") or "active")
    if status == "expired":
        return {**sub, "plan": "free", "cancelAtPeriodEnd": False}

    current_now = _ensure_utc(now) or datetime.now(UTC)
    period_end = _ensure_utc(sub.get("currentPeriodEnd"))
    if period_end is not None:
        grace = timedelta(days=PRO_GRACE_PERIOD_DAYS) if status == "past_due" else timedelta(0)
        if current_now > period_end + grace:
            updated = await database.upsert_subscription(
                user_id,
                plan="free",
                status="expired",
                billing_cycle=sub.get("billingCycle"),
                provider=sub.get("provider"),
                provider_customer_id=sub.get("providerCustomerId"),
                provider_subscription_id=sub.get("providerSubscriptionId"),
                current_period_start=_ensure_utc(sub.get("currentPeriodStart")),
                current_period_end=period_end,
                cancel_at_period_end=False,
            )
            return updated

    return sub


async def get_billing_status(
    user_id: str,
    now: datetime | None = None,
) -> dict[str, Any]:
    """Повертає повний статус підписки та квот для клієнта."""
    sub = await get_effective_subscription(user_id, now=now)
    effective_plan = "pro" if sub.get("plan") == "pro" else "free"
    limits = get_plan_limits(effective_plan)
    period_key, reset_at = compute_usage_period(
        effective_plan,
        _ensure_utc(sub.get("currentPeriodStart")),
        now=now,
    )

    if database.is_db_configured():
        try:
            generations_used = await database.get_usage_count(user_id, period_key)
            patreon_link = await database.get_provider_link(user_id, "patreon")
            tg_link = await database.get_provider_link(user_id, "telegram_stars")
        except (asyncpg.UndefinedTableError, asyncpg.PostgresConnectionError, OSError):
            generations_used = 0
            patreon_link = None
            tg_link = None
    else:
        generations_used = 0
        patreon_link = None
        tg_link = None

    return {
        "plan": effective_plan,
        "status": sub.get("status") or "active",
        "billingCycle": sub.get("billingCycle"),
        "provider": sub.get("provider"),
        "currentPeriodStart": _iso_or_none(sub.get("currentPeriodStart")),
        "currentPeriodEnd": _iso_or_none(sub.get("currentPeriodEnd")),
        "cancelAtPeriodEnd": bool(sub.get("cancelAtPeriodEnd")),
        "generationsUsed": generations_used,
        "generationsLimit": limits.monthly_generations,
        "dailyLimit": limits.daily_limit,
        "perMinuteLimit": limits.per_minute_limit,
        "maxUploadBytes": limits.max_upload_bytes,
        "maxUploadMb": limits.max_upload_mb,
        "resetAt": reset_at.isoformat(),
        "periodKey": period_key,
        "providers": {
            "patreonEnabled": is_patreon_configured(),
            "telegramStarsEnabled": is_telegram_stars_configured(),
            "patreonConnected": bool(patreon_link),
            "telegramConnected": bool(tg_link),
            "telegramBotUrl": await telegram_bot.get_bot_url(),
            "patreonCampaignUrl": get_patreon_campaign_url() or None,
            "starsAmount": get_stars_amount(),
            "priceMonthlyUsd": PLANS["pro"].price_monthly_usd,
            "priceYearlyUsd": PLANS["pro"].price_yearly_usd,
        },
    }


async def check_and_reserve_generation(
    user_id: str,
    now: datetime | None = None,
) -> tuple[PlanLimits, str | None]:
    """Перевіряє місячний ліміт і атомарно списує 1 генерацію.

    Якщо БД не налаштована (наприклад, unit-тести без Postgres), повертає (limits, None).
    """
    sub = await get_effective_subscription(user_id, now=now)
    effective_plan = "pro" if sub.get("plan") == "pro" else "free"
    limits = get_plan_limits(effective_plan)
    period_key, reset_at = compute_usage_period(
        effective_plan,
        _ensure_utc(sub.get("currentPeriodStart")),
        now=now,
    )

    if not database.is_db_configured():
        return limits, None

    try:
        allowed, used = await database.increment_usage_if_under_limit(
            user_id,
            period_key,
            limits.monthly_generations,
        )
    except (
        asyncpg.UndefinedTableError,
        asyncpg.ForeignKeyViolationError,
        asyncpg.PostgresConnectionError,
        OSError,
    ):
        return limits, None
    if not allowed:
        raise HTTPException(
            status_code=402,
            detail={
                "code": "monthly_quota_exceeded",
                "message": (
                    f"Вичерпано місячний ліміт ({used}/{limits.monthly_generations} генерацій). "
                    "Оновіть тариф до Pro або дочекайтеся скидання квоти."
                ),
                "plan": effective_plan,
                "used": used,
                "limit": limits.monthly_generations,
                "reset_at": reset_at.isoformat(),
            },
        )
    return limits, period_key


async def refund_generation(user_id: str, period_key: str | None) -> None:
    """Повертає 1 генерацію при помилці AI або скасуванні користувачем."""
    if not period_key or not database.is_db_configured():
        return
    with contextlib.suppress(Exception):
        await database.decrement_usage(user_id, period_key)


async def _apply_patreon_entitlement(user_id: str, entitlement: dict[str, Any]) -> dict[str, Any]:
    patreon_user_id = str(entitlement.get("patreonUserId") or "")
    if patreon_user_id:
        await database.upsert_provider_link(
            user_id=user_id,
            provider="patreon",
            external_user_id=patreon_user_id,
            external_email=entitlement.get("email"),
            external_username=entitlement.get("fullName"),
        )

    if entitlement.get("isActive"):
        return await database.upsert_subscription(
            user_id,
            plan="pro",
            status="active",
            billing_cycle=entitlement.get("billingCycle") or "monthly",
            provider="patreon",
            provider_customer_id=patreon_user_id or None,
            provider_subscription_id=entitlement.get("memberId") or None,
            current_period_start=entitlement.get("periodStart") or datetime.now(UTC),
            current_period_end=entitlement.get("periodEnd")
            or (datetime.now(UTC) + timedelta(days=30)),
            cancel_at_period_end=False,
        )

    existing = await database.get_subscription(user_id)
    if existing and existing.get("provider") == "patreon" and existing.get("plan") == "pro":
        return await database.upsert_subscription(
            user_id,
            plan="free",
            status="expired",
            billing_cycle=existing.get("billingCycle"),
            provider="patreon",
            provider_customer_id=patreon_user_id or existing.get("providerCustomerId"),
            provider_subscription_id=existing.get("providerSubscriptionId"),
            current_period_start=existing.get("currentPeriodStart"),
            current_period_end=existing.get("currentPeriodEnd"),
            cancel_at_period_end=False,
        )
    return existing or _default_free_subscription(user_id)


async def complete_patreon_oauth(code: str, state_token: str) -> dict[str, Any]:
    """Завершує Patreon OAuth callback: прив'язує акаунт та активує Pro, якщо є підписка."""
    parsed = verify_state(state_token)
    if not parsed or parsed.get("p") != "patreon" or not parsed.get("uid"):
        raise HTTPException(status_code=400, detail="Недійсний або прострочений state Patreon")

    user_id = str(parsed["uid"])
    token_data = await exchange_code_for_token(code)
    identity = await fetch_patreon_identity(str(token_data["access_token"]))
    entitlement = extract_pro_entitlement(identity)
    sub = await _apply_patreon_entitlement(user_id, entitlement)
    return {
        "userId": user_id,
        "activated": bool(entitlement.get("isActive")),
        "subscription": sub,
    }


async def sync_patreon_for_user(
    user_id: str,
    user_email: str | None = None,
) -> dict[str, Any]:
    """Синхронізує статус підписки Patreon або повертає OAuth URL для авторизації."""
    link = (
        await database.get_provider_link(user_id, "patreon")
        if database.is_db_configured()
        else None
    )
    ext_id = link.get("externalUserId") if link else None
    email = (link.get("externalEmail") if link else None) or user_email

    member_payload = await fetch_campaign_member_by_user(external_user_id=ext_id, email=email)
    if member_payload is not None:
        entitlement = extract_pro_entitlement(member_payload)
        sub = await _apply_patreon_entitlement(user_id, entitlement)
        return {
            "synced": True,
            "activated": bool(entitlement.get("isActive")),
            "subscription": sub,
            "oauthUrl": None,
        }

    if is_patreon_configured():
        return {
            "synced": False,
            "activated": False,
            "oauthUrl": build_patreon_oauth_url(user_id),
        }

    raise HTTPException(status_code=503, detail="Patreon API не налаштовано на сервері")


async def handle_patreon_webhook(
    event_name: str,
    raw_body: bytes,
    signature: str | None,
    event_id_header: str | None = None,
) -> dict[str, Any]:
    """Обробляє вебхук Patreon з перевіркою HMAC-MD5 та ідемпотентністю."""
    if not verify_patreon_webhook_signature(raw_body, signature):
        raise HTTPException(status_code=401, detail="Невірний підпис Patreon webhook")

    try:
        payload = json.loads(raw_body.decode("utf-8"))
    except (UnicodeDecodeError, json.JSONDecodeError) as exc:
        raise HTTPException(status_code=400, detail="Некоректний JSON Patreon webhook") from exc

    parsed = parse_patreon_webhook(
        event_name=event_name,
        payload=payload,
        raw_body=raw_body,
        event_id_header=event_id_header,
    )

    async with database.transaction():
        user_id: str | None = None
        if parsed["patreonUserId"]:
            user_id = await database.find_user_id_by_provider_link(
                "patreon", parsed["patreonUserId"]
            )
        if not user_id and parsed["email"]:
            user_id = await database.find_user_id_by_auth_email(parsed["email"])

        recorded = await database.record_payment_event(
            provider="patreon",
            provider_event_id=parsed["eventId"],
            event_type=parsed["eventType"],
            payload=payload,
            user_id=user_id,
        )
        if not recorded:
            return {"ok": True, "duplicate": True, "userId": user_id}

        if not user_id:
            return {"ok": True, "duplicate": False, "userId": None, "unmatched": True}

        if parsed["patreonUserId"]:
            await database.upsert_provider_link(
                user_id=user_id,
                provider="patreon",
                external_user_id=parsed["patreonUserId"],
                external_email=parsed["email"],
            )

        action = parsed["action"]
        if action == "activate":
            await database.upsert_subscription(
                user_id,
                plan="pro",
                status="active",
                billing_cycle=parsed["billingCycle"] or "monthly",
                provider="patreon",
                provider_customer_id=parsed["patreonUserId"] or None,
                provider_subscription_id=parsed["memberId"] or None,
                current_period_start=parsed["periodStart"] or datetime.now(UTC),
                current_period_end=parsed["periodEnd"] or (datetime.now(UTC) + timedelta(days=30)),
                cancel_at_period_end=False,
            )
        elif action == "cancel":
            await database.set_subscription_cancel_at_period_end(user_id, True)
        else:
            existing = await database.get_subscription(user_id)
            if existing and existing.get("provider") in (None, "patreon"):
                await database.upsert_subscription(
                    user_id,
                    plan="free",
                    status="expired",
                    billing_cycle=existing.get("billingCycle"),
                    provider="patreon",
                    provider_customer_id=parsed["patreonUserId"]
                    or existing.get("providerCustomerId"),
                    provider_subscription_id=parsed["memberId"]
                    or existing.get("providerSubscriptionId"),
                    current_period_start=existing.get("currentPeriodStart"),
                    current_period_end=existing.get("currentPeriodEnd"),
                    cancel_at_period_end=False,
                )

    return {"ok": True, "duplicate": False, "userId": user_id, "action": action}


async def handle_telegram_webhook(
    update: dict[str, Any],
    secret_header: str | None,
) -> dict[str, Any]:
    """Обробляє Telegram Bot API webhook (pre_checkout_query, successful_payment, refunded_payment)."""
    if not verify_telegram_webhook_secret(secret_header):
        raise HTTPException(status_code=401, detail="Невірний секретний токен Telegram webhook")

    if "pre_checkout_query" in update and isinstance(update["pre_checkout_query"], dict):
        pq = update["pre_checkout_query"]
        query_id = str(pq.get("id") or "")
        currency = str(pq.get("currency") or "")
        raw_pq_from = pq.get("from")
        pq_from: dict[str, Any] = raw_pq_from if isinstance(raw_pq_from, dict) else {}
        pq_uid = str(pq_from.get("id") or "")
        pq_lang = await telegram_bot.get_user_bot_lang(pq_uid)
        uid = verify_telegram_invoice_payload(pq.get("invoice_payload"))
        raw_amount = pq.get("total_amount")
        amount_ok = (
            isinstance(raw_amount, int)
            and not isinstance(raw_amount, bool)
            and raw_amount >= get_stars_amount()
        )
        valid = bool(query_id and currency == "XTR" and uid and amount_ok)
        if not valid:
            if query_id and currency == "XTR" and uid and not amount_ok:
                err_msg = (
                    "Payment amount does not match the current plan price. Please refresh the page and create a new invoice."
                    if pq_lang == "en"
                    else "Сума оплати не відповідає актуальному тарифу. Оновіть сторінку та створіть інвойс повторно."
                )
            else:
                err_msg = (
                    "Invalid payment request. Please create a new invoice on the website."
                    if pq_lang == "en"
                    else "Недійсний запит оплати. Оформіть інвойс повторно на сайті."
                )
        else:
            err_msg = None
        await answer_pre_checkout_query(
            query_id,
            ok=valid,
            error_message=err_msg,
        )
        return {"ok": True, "type": "pre_checkout_query", "approved": valid}

    if "callback_query" in update and isinstance(update["callback_query"], dict):
        return await telegram_bot.handle_callback_query(update["callback_query"])

    msg = update.get("message")
    if not isinstance(msg, dict):
        return {"ok": True, "ignored": True}

    from_user = msg.get("from") or {}
    tg_user_id = str(from_user.get("id") or "")
    tg_username = str(from_user.get("username") or "").strip() or None
    msg_lang = await telegram_bot.get_user_bot_lang(tg_user_id)
    raw_chat = msg.get("chat")
    chat: dict[str, Any] = raw_chat if isinstance(raw_chat, dict) else {}
    chat_id = chat.get("id")

    if isinstance(msg.get("successful_payment"), dict):
        sp = msg["successful_payment"]
        if sp.get("currency") != "XTR":
            return {"ok": True, "ignored": True}

        raw_amount = sp.get("total_amount")
        if (
            not isinstance(raw_amount, int)
            or isinstance(raw_amount, bool)
            or raw_amount < get_stars_amount()
        ):
            return {"ok": True, "ignored": True, "reason": "invalid_amount"}

        charge_id = str(sp.get("telegram_payment_charge_id") or f"tg_{update.get('update_id', '')}")
        now = datetime.now(UTC)
        exp_ts = sp.get("subscription_expiration_date")
        if isinstance(exp_ts, int | float) and exp_ts > 0:
            period_end = datetime.fromtimestamp(int(exp_ts), tz=UTC)
        else:
            period_end = now + timedelta(seconds=TELEGRAM_SUBSCRIPTION_PERIOD_SEC)

        async with database.transaction():
            user_id: str | None = verify_telegram_invoice_payload(sp.get("invoice_payload"))
            if not user_id and tg_user_id:
                user_id = await database.find_user_id_by_provider_link("telegram_stars", tg_user_id)

            recorded = await database.record_payment_event(
                provider="telegram_stars",
                provider_event_id=f"sp:{charge_id}",
                event_type="successful_payment",
                payload=update,
                user_id=user_id,
            )
            if not recorded:
                return {"ok": True, "duplicate": True, "userId": user_id}

            if not user_id:
                return {"ok": True, "duplicate": False, "userId": None, "unmatched": True}

            if tg_user_id:
                await database.upsert_provider_link(
                    user_id=user_id,
                    provider="telegram_stars",
                    external_user_id=tg_user_id,
                    external_username=tg_username,
                )

            await database.upsert_subscription(
                user_id,
                plan="pro",
                status="active",
                billing_cycle="monthly",
                provider="telegram_stars",
                provider_customer_id=tg_user_id or None,
                provider_subscription_id=charge_id,
                current_period_start=now,
                current_period_end=period_end,
                cancel_at_period_end=False,
            )
        if chat_id:
            await telegram_bot.notify_payment_success(chat_id, period_end, lang=msg_lang)
        return {"ok": True, "type": "successful_payment", "userId": user_id}

    if isinstance(msg.get("refunded_payment"), dict):
        rp = msg["refunded_payment"]
        charge_id = str(rp.get("telegram_payment_charge_id") or f"rf_{update.get('update_id', '')}")
        downgraded = False
        async with database.transaction():
            user_id = verify_telegram_invoice_payload(rp.get("invoice_payload"))
            if not user_id and tg_user_id:
                user_id = await database.find_user_id_by_provider_link("telegram_stars", tg_user_id)

            recorded = await database.record_payment_event(
                provider="telegram_stars",
                provider_event_id=f"rf:{charge_id}",
                event_type="refunded_payment",
                payload=update,
                user_id=user_id,
            )
            if not recorded:
                return {"ok": True, "duplicate": True, "userId": user_id}

            if user_id:
                existing = await database.get_subscription(user_id)
                if existing is None or existing.get("provider") in (None, "telegram_stars"):
                    await database.upsert_subscription(
                        user_id,
                        plan="free",
                        status="expired",
                        billing_cycle=existing.get("billingCycle") if existing else "monthly",
                        provider="telegram_stars",
                        provider_customer_id=tg_user_id
                        or (existing.get("providerCustomerId") if existing else None),
                        provider_subscription_id=charge_id,
                        current_period_start=existing.get("currentPeriodStart")
                        if existing
                        else None,
                        current_period_end=datetime.now(UTC),
                        cancel_at_period_end=False,
                    )
                    downgraded = True
        if downgraded and chat_id:
            await telegram_bot.notify_payment_refunded(chat_id, lang=msg_lang)
        return {"ok": True, "type": "refunded_payment", "userId": user_id}

    if isinstance(msg.get("text"), str) and chat_id:
        return await telegram_bot.handle_bot_message(msg)

    return {"ok": True, "ignored": True}


async def cancel_user_subscription(user_id: str) -> dict[str, Any]:
    """Скасовує автопродовження Pro або повертає посилання на керування Patreon."""
    sub = await get_effective_subscription(user_id)
    if sub.get("plan") != "pro":
        raise HTTPException(status_code=400, detail="У вас немає активної Pro-підписки")

    provider = sub.get("provider")
    if provider == "patreon":
        return {
            "canceled": False,
            "manageUrl": PATREON_MANAGE_MEMBERSHIPS_URL,
            "message": "Керувати або скасувати підписку Patreon можна в налаштуваннях членства Patreon.",
        }

    if provider == "telegram_stars":
        tg_user_id_raw = sub.get("providerCustomerId")
        charge_id = sub.get("providerSubscriptionId")
        if tg_user_id_raw and charge_id and is_telegram_stars_configured():
            try:
                await cancel_telegram_star_subscription(int(tg_user_id_raw), str(charge_id))
            except Exception as exc:
                err_lower = str(exc).lower()
                already_canceled = any(
                    marker in err_lower
                    for marker in (
                        "already",
                        "not found",
                        "subscription_not_found",
                        "canceled",
                        "expired",
                    )
                )
                if not already_canceled:
                    raise HTTPException(
                        status_code=502,
                        detail=f"Не вдалося вимкнути автопродовження в Telegram: {exc}",
                    ) from exc
        updated = await database.set_subscription_cancel_at_period_end(user_id, True)
        return {
            "canceled": True,
            "cancelAtPeriodEnd": True,
            "currentPeriodEnd": _iso_or_none(
                updated.get("currentPeriodEnd") if updated else sub.get("currentPeriodEnd")
            ),
            "message": "Автопродовження Telegram Stars вимкнено. Доступ Pro зберігається до кінця оплаченого періоду.",
        }

    updated = await database.set_subscription_cancel_at_period_end(user_id, True)
    return {
        "canceled": True,
        "cancelAtPeriodEnd": True,
        "currentPeriodEnd": _iso_or_none(
            updated.get("currentPeriodEnd") if updated else sub.get("currentPeriodEnd")
        ),
        "message": "Автопродовження підписки вимкнено.",
    }
