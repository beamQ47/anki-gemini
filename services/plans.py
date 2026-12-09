"""Конфігурація тарифних планів (Free / Pro), лімітів та періодів скидання квоти."""

from __future__ import annotations

import os
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from typing import Literal

PlanName = Literal["free", "pro"]
BillingCycle = Literal["monthly", "yearly"]
SubscriptionStatus = Literal["active", "past_due", "canceled", "expired"]
PaymentProviderName = Literal["patreon", "telegram_stars", "manual"]

FREE_MAX_UPLOAD_BYTES = 8 * 1024 * 1024
PRO_MAX_UPLOAD_BYTES = 25 * 1024 * 1024
PRO_CYCLE_DAYS = 30
PRO_GRACE_PERIOD_DAYS = 3


def get_pro_stars_amount() -> int:
    """Повертає вартість Pro у Telegram Stars (за замовчуванням 250 XTR)."""
    raw = (os.getenv("TELEGRAM_PRO_STARS_AMOUNT") or "").strip()
    if raw:
        try:
            val = int(raw)
            if val > 0:
                return val
        except ValueError:
            pass
    return 250


@dataclass(frozen=True)
class PlanLimits:
    """Квоти та цінові параметри тарифного плану."""

    plan: PlanName
    monthly_generations: int
    daily_limit: int
    per_minute_limit: int
    max_upload_bytes: int
    price_monthly_usd: float
    price_yearly_usd: float
    stars_monthly: int

    @property
    def max_upload_mb(self) -> int:
        return max(1, self.max_upload_bytes // (1024 * 1024))


PLANS: dict[PlanName, PlanLimits] = {
    "free": PlanLimits(
        plan="free",
        monthly_generations=30,
        daily_limit=10,
        per_minute_limit=5,
        max_upload_bytes=FREE_MAX_UPLOAD_BYTES,
        price_monthly_usd=0.0,
        price_yearly_usd=0.0,
        stars_monthly=0,
    ),
    "pro": PlanLimits(
        plan="pro",
        monthly_generations=500,
        daily_limit=50,
        per_minute_limit=10,
        max_upload_bytes=PRO_MAX_UPLOAD_BYTES,
        price_monthly_usd=4.99,
        price_yearly_usd=44.99,
        stars_monthly=250,
    ),
}


def get_plan_limits(plan: str | None) -> PlanLimits:
    """Повертає параметри лімітів для плану ('free' або 'pro')."""
    normalized: PlanName = "pro" if (plan or "").strip().lower() == "pro" else "free"
    base = PLANS[normalized]
    if normalized == "pro":
        stars = get_pro_stars_amount()
        if stars != base.stars_monthly:
            return PlanLimits(
                plan=base.plan,
                monthly_generations=base.monthly_generations,
                daily_limit=base.daily_limit,
                per_minute_limit=base.per_minute_limit,
                max_upload_bytes=base.max_upload_bytes,
                price_monthly_usd=base.price_monthly_usd,
                price_yearly_usd=base.price_yearly_usd,
                stars_monthly=stars,
            )
    return base


def _ensure_utc(dt: datetime) -> datetime:
    if dt.tzinfo is None:
        return dt.replace(tzinfo=UTC)
    return dt.astimezone(UTC)


def compute_usage_period(
    plan: str,
    current_period_start: datetime | None = None,
    now: datetime | None = None,
) -> tuple[str, datetime]:
    """Обчислює (period_key, reset_at) для обліку місячних генерацій.

    - Free: календарний місяць (скидання 1-го числа о 00:00 UTC).
    - Pro: 30-денні білінгові цикли від дати активації.
    """
    current_now = _ensure_utc(now) if now is not None else datetime.now(UTC)
    normalized = (plan or "free").strip().lower()

    if normalized == "pro":
        start = _ensure_utc(current_period_start) if current_period_start is not None else current_now
        if current_now < start:
            cycle_start = start
        else:
            elapsed_seconds = (current_now - start).total_seconds()
            cycle_idx = max(0, int(elapsed_seconds // (PRO_CYCLE_DAYS * 86400)))
            cycle_start = start + timedelta(days=PRO_CYCLE_DAYS * cycle_idx)
        reset_at = cycle_start + timedelta(days=PRO_CYCLE_DAYS)
        return f"pro:{cycle_start.strftime('%Y-%m-%d')}", reset_at

    next_year = current_now.year + (1 if current_now.month == 12 else 0)
    next_month = 1 if current_now.month == 12 else current_now.month + 1
    reset_at = datetime(next_year, next_month, 1, 0, 0, 0, tzinfo=UTC)
    return f"free:{current_now.strftime('%Y-%m')}", reset_at
