"""HMAC-SHA256 підпис та перевірка state/payload токенів для OAuth і платежів."""

from __future__ import annotations

import base64
import hashlib
import hmac
import json
import os
import time
from typing import Any


def _get_signing_secret() -> bytes:
    for env_name in ("BILLING_SIGNING_SECRET", "TELEGRAM_BOT_TOKEN", "PATREON_CLIENT_SECRET", "SUPABASE_ANON_KEY"):
        val = (os.getenv(env_name) or "").strip()
        if val:
            return hashlib.sha256(f"anki-billing:{val}".encode()).digest()
    return hashlib.sha256(b"anki-billing:dev-fallback-secret").digest()


def _b64url_encode(data: bytes) -> str:
    return base64.urlsafe_b64encode(data).rstrip(b"=").decode("ascii")


def _b64url_decode(token: str) -> bytes:
    padding = "=" * (-len(token) % 4)
    return base64.urlsafe_b64decode(token + padding)


def sign_state(payload: dict[str, Any], ttl_sec: int = 1800) -> str:
    """Кодує та підписує словник payload з часом життя ttl_sec."""
    body = dict(payload)
    body["exp"] = int(time.time()) + max(1, ttl_sec)
    raw = json.dumps(body, separators=(",", ":"), sort_keys=True, ensure_ascii=False).encode("utf-8")
    encoded = _b64url_encode(raw)
    sig = hmac.new(_get_signing_secret(), encoded.encode("ascii"), hashlib.sha256).digest()
    return f"{encoded}.{_b64url_encode(sig)}"


def verify_state(token: str | None, *, ignore_expiry: bool = False) -> dict[str, Any] | None:
    """Перевіряє підпис і термін дії токена. Повертає payload або None."""
    if not token or "." not in token:
        return None
    try:
        encoded, sig_part = token.split(".", 1)
        expected_sig = hmac.new(_get_signing_secret(), encoded.encode("ascii"), hashlib.sha256).digest()
        actual_sig = _b64url_decode(sig_part)
        if not hmac.compare_digest(expected_sig, actual_sig):
            return None
        parsed = json.loads(_b64url_decode(encoded).decode("utf-8"))
        if not isinstance(parsed, dict):
            return None
        if not ignore_expiry:
            exp = parsed.get("exp")
            if not isinstance(exp, int | float) or time.time() > float(exp):
                return None
        return parsed
    except Exception:
        return None


def sign_compact_uid(user_id: str, *, prefix: str = "tg1") -> str:
    """Кодує user_id у компактний підписаний токен (до 128 байтів для Telegram invoice_payload)."""
    uid = user_id.strip()
    if not uid:
        raise ValueError("user_id cannot be empty")
    sig = hmac.new(
        _get_signing_secret(),
        f"{prefix}:{uid}".encode(),
        hashlib.sha256,
    ).digest()[:16]
    return f"{prefix}.{uid}.{_b64url_encode(sig)}"


def verify_compact_uid(token: str | None, *, prefix: str = "tg1") -> str | None:
    """Перевіряє компактний підписаний токен і повертає user_id або None."""
    if not token or token.count(".") != 2:
        return None
    try:
        tok_prefix, uid, sig_part = token.split(".", 2)
        if tok_prefix != prefix or not uid:
            return None
        expected_sig = hmac.new(
            _get_signing_secret(),
            f"{prefix}:{uid}".encode(),
            hashlib.sha256,
        ).digest()[:16]
        actual_sig = _b64url_decode(sig_part)
        if not hmac.compare_digest(expected_sig, actual_sig):
            return None
        return uid
    except Exception:
        return None
