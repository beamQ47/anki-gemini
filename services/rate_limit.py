"""In-memory per-user rate limiter для захисту квоти Gemini API на /api/chat."""

import os
import time
from collections import deque

DEFAULT_PER_MIN = 12
DEFAULT_PER_DAY = 120


def _read_positive_int(env_name: str, default: int) -> int:
    raw = (os.getenv(env_name) or "").strip()
    if not raw:
        return default
    try:
        val = int(raw)
        return val if val > 0 else default
    except ValueError:
        return default


class UserRateLimiter:
    """Sliding-window обмежувач запитів на хвилину та на добу для кожного user_id."""

    def __init__(self, per_minute: int | None = None, per_day: int | None = None) -> None:
        self._per_minute_override = per_minute
        self._per_day_override = per_day
        self._hits: dict[str, deque[float]] = {}

    @property
    def per_minute(self) -> int:
        if self._per_minute_override is not None:
            return self._per_minute_override
        return _read_positive_int("CHAT_RATE_LIMIT_PER_MIN", DEFAULT_PER_MIN)

    @property
    def per_day(self) -> int:
        if self._per_day_override is not None:
            return self._per_day_override
        return _read_positive_int("CHAT_RATE_LIMIT_PER_DAY", DEFAULT_PER_DAY)

    def _prune(self, bucket: deque[float], now: float) -> None:
        day_cutoff = now - 86400.0
        while bucket and bucket[0] <= day_cutoff:
            bucket.popleft()

    def check_and_record(
        self,
        user_id: str,
        *,
        per_minute: int | None = None,
        per_day: int | None = None,
    ) -> tuple[bool, int]:
        """Перевіряє ліміт і фіксує запит. Повертає (allowed, retry_after_seconds)."""
        now = time.monotonic()
        if len(self._hits) > 2048:
            stale = [
                uid
                for uid, b in self._hits.items()
                if not b or (now - b[-1]) > 86400.0
            ]
            for uid in stale:
                self._hits.pop(uid, None)

        bucket = self._hits.setdefault(user_id, deque())
        self._prune(bucket, now)

        day_limit = per_day if (per_day is not None and per_day > 0) else self.per_day
        if len(bucket) >= day_limit:
            retry_after = max(1, int(86400.0 - (now - bucket[0])) + 1)
            return False, retry_after

        min_limit = per_minute if (per_minute is not None and per_minute > 0) else self.per_minute
        min_cutoff = now - 60.0
        recent_minute = [ts for ts in bucket if ts > min_cutoff]
        if len(recent_minute) >= min_limit:
            retry_after = max(1, int(60.0 - (now - recent_minute[0])) + 1)
            return False, retry_after

        bucket.append(now)
        return True, 0

    def reset(self) -> None:
        self._hits.clear()


_chat_rate_limiter = UserRateLimiter()


def get_chat_rate_limiter() -> UserRateLimiter:
    return _chat_rate_limiter
