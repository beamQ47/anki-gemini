"""Інтеграція Patreon API v2: OAuth2, перевірка членства та вебхуки."""

from __future__ import annotations

import hashlib
import hmac
import os
from datetime import UTC, datetime, timedelta
from typing import Any
from urllib.parse import urlencode

import httpx

from services.payments.signing import sign_state

PATREON_AUTHORIZE_URL = "https://www.patreon.com/oauth2/authorize"
PATREON_TOKEN_URL = "https://www.patreon.com/api/oauth2/token"
PATREON_IDENTITY_URL = "https://www.patreon.com/api/oauth2/v2/identity"
PATREON_MANAGE_MEMBERSHIPS_URL = "https://www.patreon.com/settings/memberships"


def _env(name: str, default: str = "") -> str:
    return (os.getenv(name) or default).strip()


def is_patreon_configured() -> bool:
    """True, якщо задані OAuth-ключі Patreon."""
    return bool(_env("PATREON_CLIENT_ID") and _env("PATREON_CLIENT_SECRET") and _env("PATREON_REDIRECT_URI"))


def get_patreon_campaign_url() -> str:
    return _env("PATREON_CAMPAIGN_URL")


def get_pro_min_cents() -> int:
    raw = _env("PATREON_PRO_MIN_CENTS", "499")
    try:
        val = int(raw)
        return val if val > 0 else 499
    except ValueError:
        return 499


def build_patreon_oauth_url(user_id: str, billing_cycle: str = "monthly") -> str:
    """Генерує URL для авторизації Patreon OAuth2 з підписаним state."""
    client_id = _env("PATREON_CLIENT_ID")
    redirect_uri = _env("PATREON_REDIRECT_URI")
    if not (client_id and redirect_uri):
        raise ValueError("Patreon OAuth не налаштовано (PATREON_CLIENT_ID / PATREON_REDIRECT_URI)")

    state = sign_state({"uid": user_id, "cycle": billing_cycle, "p": "patreon"}, ttl_sec=1800)
    params = {
        "response_type": "code",
        "client_id": client_id,
        "redirect_uri": redirect_uri,
        "scope": "identity identity[email] identity.memberships",
        "state": state,
    }
    return f"{PATREON_AUTHORIZE_URL}?{urlencode(params)}"


async def exchange_code_for_token(code: str) -> dict[str, Any]:
    """Обмінює authorization code Patreon на access_token."""
    data = {
        "code": code,
        "grant_type": "authorization_code",
        "client_id": _env("PATREON_CLIENT_ID"),
        "client_secret": _env("PATREON_CLIENT_SECRET"),
        "redirect_uri": _env("PATREON_REDIRECT_URI"),
    }
    async with httpx.AsyncClient(timeout=15.0) as client:
        resp = await client.post(PATREON_TOKEN_URL, data=data)
        resp.raise_for_status()
        payload = resp.json()
        if not isinstance(payload, dict) or not payload.get("access_token"):
            raise ValueError("Patreon не повернув access_token")
        return payload


async def fetch_patreon_identity(access_token: str) -> dict[str, Any]:
    """Завантажує профіль та поточні підписки користувача з Patreon API v2."""
    params = {
        "include": "memberships,memberships.currently_entitled_tiers",
        "fields[user]": "email,full_name",
        "fields[member]": (
            "patron_status,currently_entitled_amount_cents,"
            "next_charge_date,last_charge_date,will_pay_amount_cents"
        ),
    }
    headers = {"Authorization": f"Bearer {access_token}"}
    async with httpx.AsyncClient(timeout=15.0) as client:
        resp = await client.get(PATREON_IDENTITY_URL, params=params, headers=headers)
        resp.raise_for_status()
        payload = resp.json()
        if not isinstance(payload, dict):
            raise ValueError("Некоректна відповідь Patreon identity")
        return payload


async def fetch_campaign_member_by_user(
    external_user_id: str | None = None,
    email: str | None = None,
) -> dict[str, Any] | None:
    """Шукає запис учасника кампанії через PATREON_CREATOR_ACCESS_TOKEN (для кнопки Синхронізувати)."""
    creator_token = _env("PATREON_CREATOR_ACCESS_TOKEN")
    campaign_id = _env("PATREON_CAMPAIGN_ID")
    if not (creator_token and campaign_id):
        return None

    headers = {"Authorization": f"Bearer {creator_token}"}
    url: str | None = f"https://www.patreon.com/api/oauth2/v2/campaigns/{campaign_id}/members"
    params: dict[str, str] | None = {
        "include": "user,currently_entitled_tiers",
        "fields[user]": "email,full_name",
        "fields[member]": (
            "patron_status,currently_entitled_amount_cents,"
            "next_charge_date,last_charge_date,will_pay_amount_cents,email"
        ),
        "page[count]": "200",
    }
    target_email = (email or "").strip().lower()

    async with httpx.AsyncClient(timeout=15.0) as client:
        for _ in range(10):
            if not url:
                break
            resp = await client.get(url, params=params, headers=headers)
            resp.raise_for_status()
            body = resp.json()
            params = None
            users_by_id: dict[str, dict[str, Any]] = {}
            for inc in body.get("included") or []:
                if isinstance(inc, dict) and inc.get("type") == "user":
                    users_by_id[str(inc.get("id", ""))] = inc

            for member in body.get("data") or []:
                if not isinstance(member, dict):
                    continue
                user_rel = ((member.get("relationships") or {}).get("user") or {}).get("data") or {}
                m_uid = str(user_rel.get("id") or "")
                m_attrs = member.get("attributes") or {}
                u_attrs = (users_by_id.get(m_uid) or {}).get("attributes") or {}
                m_email = str(m_attrs.get("email") or u_attrs.get("email") or "").strip().lower()
                if (external_user_id and m_uid == str(external_user_id)) or (target_email and m_email == target_email):
                    return {"data": users_by_id.get(m_uid) or {"id": m_uid, "attributes": u_attrs}, "included": [member]}

            url = (body.get("links") or {}).get("next")
    return None


def _parse_iso_datetime(raw: Any) -> datetime | None:
    if not isinstance(raw, str) or not raw.strip():
        return None
    try:
        dt = datetime.fromisoformat(raw.strip().replace("Z", "+00:00"))
        if dt.tzinfo is None:
            return dt.replace(tzinfo=UTC)
        return dt.astimezone(UTC)
    except ValueError:
        return None


def _resolve_cycle_and_end(
    attrs: dict[str, Any],
    entitled_cents: int,
    now: datetime,
) -> tuple[str, datetime]:
    next_charge = _parse_iso_datetime(attrs.get("next_charge_date"))
    if next_charge is not None and next_charge > now:
        cycle = "yearly" if (next_charge - now).days > 45 or entitled_cents >= 3500 else "monthly"
        return cycle, next_charge
    cycle = "yearly" if entitled_cents >= 3500 else "monthly"
    days = 365 if cycle == "yearly" else 30
    return cycle, now + timedelta(days=days)


def extract_pro_entitlement(identity_payload: dict[str, Any], now: datetime | None = None) -> dict[str, Any]:
    """Визначає, чи має користувач активний Pro-рівень на Patreon."""
    current_now = now or datetime.now(UTC)
    user_data = identity_payload.get("data") or {}
    user_attrs = user_data.get("attributes") or {}
    patreon_user_id = str(user_data.get("id") or "")
    email = str(user_attrs.get("email") or "").strip() or None
    full_name = str(user_attrs.get("full_name") or "").strip() or None

    pro_tier_id = _env("PATREON_PRO_TIER_ID")
    min_cents = get_pro_min_cents()

    included = identity_payload.get("included") or []
    members = [item for item in included if isinstance(item, dict) and item.get("type") == "member"]

    best: dict[str, Any] | None = None
    for member in members:
        attrs = member.get("attributes") or {}
        patron_status = str(attrs.get("patron_status") or "").strip().lower()
        entitled_cents = int(attrs.get("currently_entitled_amount_cents") or 0)
        tiers_rel = ((member.get("relationships") or {}).get("currently_entitled_tiers") or {}).get("data") or []
        tier_ids = {str(t.get("id")) for t in tiers_rel if isinstance(t, dict) and t.get("id") is not None}

        tier_ok = (pro_tier_id in tier_ids) if pro_tier_id else (entitled_cents >= min_cents)
        if patron_status == "active_patron" and tier_ok:
            cycle, period_end = _resolve_cycle_and_end(attrs, entitled_cents, current_now)
            period_start = _parse_iso_datetime(attrs.get("last_charge_date")) or current_now
            best = {
                "isActive": True,
                "memberId": str(member.get("id") or ""),
                "billingCycle": cycle,
                "periodStart": period_start,
                "periodEnd": period_end,
                "entitledCents": entitled_cents,
            }
            break

    if best is None:
        first_member_id = str(members[0].get("id") or "") if members else ""
        return {
            "isActive": False,
            "patreonUserId": patreon_user_id,
            "email": email,
            "fullName": full_name,
            "memberId": first_member_id,
            "billingCycle": None,
            "periodStart": None,
            "periodEnd": None,
            "entitledCents": 0,
        }

    return {
        **best,
        "patreonUserId": patreon_user_id,
        "email": email,
        "fullName": full_name,
    }


def verify_patreon_webhook_signature(raw_body: bytes, signature: str | None) -> bool:
    """Перевіряє підпис X-Patreon-Signature (HMAC-MD5)."""
    secret = _env("PATREON_WEBHOOK_SECRET")
    if not secret or not signature:
        return False
    expected = hmac.new(secret.encode("utf-8"), raw_body, hashlib.md5).hexdigest()
    return hmac.compare_digest(expected.lower(), signature.strip().lower())


def parse_patreon_webhook(
    event_name: str,
    payload: dict[str, Any],
    raw_body: bytes,
    event_id_header: str | None = None,
    now: datetime | None = None,
) -> dict[str, Any]:
    """Розбирає payload вебхука Patreon у нормалізовану дію."""
    current_now = now or datetime.now(UTC)
    data = payload.get("data") or {}
    attrs = data.get("attributes") or {}
    relationships = data.get("relationships") or {}
    user_rel = (relationships.get("user") or {}).get("data") or {}
    patreon_user_id = str(user_rel.get("id") or "")
    member_id = str(data.get("id") or "")

    email = str(attrs.get("email") or "").strip() or None
    if not email:
        for inc in payload.get("included") or []:
            if (
                isinstance(inc, dict)
                and inc.get("type") == "user"
                and (not patreon_user_id or str(inc.get("id") or "") == patreon_user_id)
            ):
                email = str((inc.get("attributes") or {}).get("email") or "").strip() or None
                if email:
                    break

    patron_status = str(attrs.get("patron_status") or "").strip().lower()
    entitled_cents = int(attrs.get("currently_entitled_amount_cents") or 0)
    tiers_rel = (relationships.get("currently_entitled_tiers") or {}).get("data") or []
    tier_ids = {str(t.get("id")) for t in tiers_rel if isinstance(t, dict) and t.get("id") is not None}

    pro_tier_id = _env("PATREON_PRO_TIER_ID")
    min_cents = get_pro_min_cents()
    tier_ok = (pro_tier_id in tier_ids) if pro_tier_id else (entitled_cents >= min_cents)

    ev = (event_id_header or "").strip()
    if not ev:
        ev = hashlib.sha256(f"{event_name}:".encode() + raw_body).hexdigest()

    is_delete = event_name.endswith(":delete") or patron_status in ("former_patron", "declined_patron", "")
    if not is_delete and patron_status == "active_patron" and tier_ok:
        cycle, period_end = _resolve_cycle_and_end(attrs, entitled_cents, current_now)
        period_start = _parse_iso_datetime(attrs.get("last_charge_date")) or current_now
        action = "activate"
    elif event_name.endswith(":delete") or patron_status == "former_patron":
        cycle = None
        period_start = None
        period_end = _parse_iso_datetime(attrs.get("next_charge_date"))
        action = "expire" if (period_end is None or period_end <= current_now) else "cancel"
    else:
        cycle = None
        period_start = None
        period_end = None
        action = "expire"

    return {
        "eventId": ev,
        "eventType": event_name or "unknown",
        "patreonUserId": patreon_user_id,
        "memberId": member_id,
        "email": email,
        "action": action,
        "billingCycle": cycle,
        "periodStart": period_start,
        "periodEnd": period_end,
        "patronStatus": patron_status,
    }
