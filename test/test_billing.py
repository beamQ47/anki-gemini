"""Автотести підписок Free / Pro, лімітів чату, Patreon API та Telegram Stars."""

from __future__ import annotations

import hashlib
import hmac
import json
import os
import sys
from contextlib import asynccontextmanager
from datetime import UTC, datetime, timedelta
from typing import Any

import pytest
from fastapi.testclient import TestClient

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import api.dependencies as auth_deps
import api.routes.chat as chat_route
import db as database
import main
from services import billing as billing_service
from services.payments import patreon as patreon_service
from services.payments.signing import sign_state
from services.plans import compute_usage_period, get_plan_limits
from services.rate_limit import get_chat_rate_limiter


class FakeBillingStore:
    """In-memory замінник Postgres-функцій білінгу для ізольованих тестів."""

    def __init__(self) -> None:
        self.subscriptions: dict[str, dict[str, Any]] = {}
        self.usage: dict[tuple[str, str], int] = {}
        self.payment_events: set[tuple[str, str]] = set()
        self.provider_links: dict[tuple[str, str], dict[str, Any]] = {}
        self.auth_emails: dict[str, str] = {}

    def install(self, monkeypatch: pytest.MonkeyPatch) -> None:
        @asynccontextmanager
        async def _noop_tx():
            yield

        monkeypatch.setattr(database, "is_db_configured", lambda: True)
        monkeypatch.setattr(database, "transaction", _noop_tx)
        monkeypatch.setattr(database, "get_subscription", self.get_subscription)
        monkeypatch.setattr(database, "upsert_subscription", self.upsert_subscription)
        monkeypatch.setattr(
            database,
            "set_subscription_cancel_at_period_end",
            self.set_subscription_cancel_at_period_end,
        )
        monkeypatch.setattr(database, "get_usage_count", self.get_usage_count)
        monkeypatch.setattr(
            database,
            "increment_usage_if_under_limit",
            self.increment_usage_if_under_limit,
        )
        monkeypatch.setattr(database, "decrement_usage", self.decrement_usage)
        monkeypatch.setattr(database, "record_payment_event", self.record_payment_event)
        monkeypatch.setattr(database, "upsert_provider_link", self.upsert_provider_link)
        monkeypatch.setattr(database, "get_provider_link", self.get_provider_link)
        monkeypatch.setattr(
            database,
            "find_user_id_by_provider_link",
            self.find_user_id_by_provider_link,
        )
        monkeypatch.setattr(database, "find_user_id_by_auth_email", self.find_user_id_by_auth_email)

    async def get_subscription(self, user_id: str) -> dict[str, Any] | None:
        return self.subscriptions.get(user_id)

    async def upsert_subscription(
        self,
        user_id: str,
        *,
        plan: str,
        status: str,
        billing_cycle: str | None = None,
        provider: str | None = None,
        provider_customer_id: str | None = None,
        provider_subscription_id: str | None = None,
        current_period_start: datetime | None = None,
        current_period_end: datetime | None = None,
        cancel_at_period_end: bool = False,
    ) -> dict[str, Any]:
        prev = self.subscriptions.get(user_id, {})
        record = {
            "userId": user_id,
            "plan": plan,
            "status": status,
            "billingCycle": billing_cycle,
            "provider": provider,
            "providerCustomerId": provider_customer_id or prev.get("providerCustomerId"),
            "providerSubscriptionId": provider_subscription_id or prev.get("providerSubscriptionId"),
            "currentPeriodStart": current_period_start,
            "currentPeriodEnd": current_period_end,
            "cancelAtPeriodEnd": cancel_at_period_end,
        }
        self.subscriptions[user_id] = record
        return record

    async def set_subscription_cancel_at_period_end(
        self,
        user_id: str,
        cancel: bool,
    ) -> dict[str, Any] | None:
        rec = self.subscriptions.get(user_id)
        if not rec:
            return None
        rec["cancelAtPeriodEnd"] = cancel
        if cancel and rec["status"] == "active":
            rec["status"] = "canceled"
        return rec

    async def get_usage_count(self, user_id: str, period_key: str) -> int:
        return self.usage.get((user_id, period_key), 0)

    async def increment_usage_if_under_limit(
        self,
        user_id: str,
        period_key: str,
        limit: int,
    ) -> tuple[bool, int]:
        cur = self.usage.get((user_id, period_key), 0)
        if cur >= limit:
            return False, cur
        self.usage[(user_id, period_key)] = cur + 1
        return True, cur + 1

    async def decrement_usage(self, user_id: str, period_key: str) -> int:
        cur = self.usage.get((user_id, period_key), 0)
        nxt = max(0, cur - 1)
        self.usage[(user_id, period_key)] = nxt
        return nxt

    async def record_payment_event(
        self,
        provider: str,
        provider_event_id: str,
        event_type: str,
        payload: dict[str, Any],
        user_id: str | None = None,
    ) -> bool:
        key = (provider, provider_event_id)
        if key in self.payment_events:
            return False
        self.payment_events.add(key)
        return True

    async def upsert_provider_link(
        self,
        user_id: str,
        provider: str,
        external_user_id: str,
        external_email: str | None = None,
        external_username: str | None = None,
    ) -> None:
        stale_keys = [
            key
            for key, link in self.provider_links.items()
            if key[1] == provider
            and link["externalUserId"] == str(external_user_id)
            and key[0] != user_id
        ]
        for key in stale_keys:
            self.provider_links.pop(key, None)
        self.provider_links[(user_id, provider)] = {
            "userId": user_id,
            "provider": provider,
            "externalUserId": str(external_user_id),
            "externalEmail": external_email,
            "externalUsername": external_username,
        }

    async def get_provider_link(self, user_id: str, provider: str) -> dict[str, Any] | None:
        return self.provider_links.get((user_id, provider))

    async def find_user_id_by_provider_link(
        self,
        provider: str,
        external_user_id: str,
    ) -> str | None:
        for (uid, prov), link in self.provider_links.items():
            if prov == provider and link["externalUserId"] == str(external_user_id):
                return uid
        return None

    async def find_user_id_by_auth_email(self, email: str) -> str | None:
        return self.auth_emails.get(email.strip().lower())


TEST_USER_ID = "11111111-1111-4111-8111-111111111111"


@pytest.fixture(autouse=True)
def _reset_rate_limiter_and_overrides():
    get_chat_rate_limiter().reset()
    main.app.dependency_overrides[auth_deps.current_user_id] = lambda: TEST_USER_ID
    yield
    main.app.dependency_overrides.pop(auth_deps.current_user_id, None)
    get_chat_rate_limiter().reset()


def test_plan_limits_and_usage_periods(monkeypatch: pytest.MonkeyPatch) -> None:
    free = get_plan_limits("free")
    assert free.monthly_generations == 30
    assert free.daily_limit == 10
    assert free.per_minute_limit == 5
    assert free.max_upload_bytes == 8 * 1024 * 1024

    monkeypatch.setenv("TELEGRAM_PRO_STARS_AMOUNT", "300")
    pro = get_plan_limits("pro")
    assert pro.monthly_generations == 500
    assert pro.daily_limit == 50
    assert pro.per_minute_limit == 10
    assert pro.max_upload_bytes == 25 * 1024 * 1024
    assert pro.price_monthly_usd == 4.99
    assert pro.price_yearly_usd == 44.99
    assert pro.stars_monthly == 300

    dec_now = datetime(2026, 12, 15, 10, 0, tzinfo=UTC)
    key_free, reset_free = compute_usage_period("free", None, now=dec_now)
    assert key_free == "free:2026-12"
    assert reset_free == datetime(2027, 1, 1, 0, 0, tzinfo=UTC)

    pro_start = datetime(2026, 11, 1, 12, 0, tzinfo=UTC)
    key_pro, reset_pro = compute_usage_period("pro", pro_start, now=datetime(2026, 12, 5, 12, 0, tzinfo=UTC))
    assert key_pro == "pro:2026-12-01"
    assert reset_pro == datetime(2026, 12, 31, 12, 0, tzinfo=UTC)


@pytest.mark.anyio
async def test_expired_pro_auto_downgrades_and_grace_period(monkeypatch: pytest.MonkeyPatch) -> None:
    store = FakeBillingStore()
    store.install(monkeypatch)
    now = datetime(2026, 12, 9, 12, 0, tzinfo=UTC)

    await store.upsert_subscription(
        TEST_USER_ID,
        plan="pro",
        status="active",
        billing_cycle="monthly",
        provider="telegram_stars",
        current_period_start=now - timedelta(days=31),
        current_period_end=now - timedelta(hours=1),
    )
    eff = await billing_service.get_effective_subscription(TEST_USER_ID, now=now)
    assert eff["plan"] == "free"
    assert eff["status"] == "expired"

    # Для past_due діє 3-денний grace-період
    await store.upsert_subscription(
        TEST_USER_ID,
        plan="pro",
        status="past_due",
        billing_cycle="monthly",
        provider="patreon",
        current_period_start=now - timedelta(days=31),
        current_period_end=now - timedelta(days=2),
    )
    eff_grace = await billing_service.get_effective_subscription(TEST_USER_ID, now=now)
    assert eff_grace["plan"] == "pro"


def test_chat_monthly_quota_refund_and_upload_limits(monkeypatch: pytest.MonkeyPatch) -> None:
    store = FakeBillingStore()
    store.install(monkeypatch)

    canned = {
        "deck_name": "Test Deck",
        "model": {
            "fields": ["Питання", "Відповідь"],
            "css": ".card{}",
            "templates": [{"name": "Картка", "qfmt": "{{Питання}}", "afmt": "{{Відповідь}}"}],
        },
        "cards": [{"Питання": "Q1", "Відповідь": "A1"}],
    }

    async def ok_ai(*args: Any, **kwargs: Any) -> str:
        return "```json\n" + json.dumps(canned, ensure_ascii=False) + "\n```"

    orig_ask = chat_route.ask_ai
    chat_route.ask_ai = ok_ai
    try:
        period_key, _ = compute_usage_period("free", None)
        store.usage[(TEST_USER_ID, period_key)] = 29

        with TestClient(main.app) as client:
            # 30-та генерація проходить
            r1 = client.post("/api/chat", data={"message": "зроби картку", "history": "[]"})
            assert r1.status_code == 200
            assert store.usage[(TEST_USER_ID, period_key)] == 30

            # 31-ша генерація блокується 402
            r2 = client.post("/api/chat", data={"message": "ще картку", "history": "[]"})
            assert r2.status_code == 402
            assert r2.json()["detail"]["code"] == "monthly_quota_exceeded"

            # На Free файл 9 МБ блокується 413
            big_free = b"x" * (9 * 1024 * 1024)
            r_file_free = client.post(
                "/api/chat",
                data={"message": "файл", "history": "[]"},
                files={"document": ("notes.txt", big_free, "text/plain")},
            )
            assert r_file_free.status_code == 413
            assert r_file_free.json()["detail"]["code"] == "file_too_large"
            assert r_file_free.json()["detail"]["max_mb"] == 8

            # Помилка AI повертає списану генерацію
            store.usage[(TEST_USER_ID, period_key)] = 5

            # Polling статусу задачі й скасування не списують місячну квоту
            r_job = client.get("/api/chat/jobs/unknown-job")
            assert r_job.status_code == 404
            r_cancel = client.post("/api/chat/cancel")
            assert r_cancel.status_code == 200
            assert store.usage[(TEST_USER_ID, period_key)] == 5

            async def failing_ai(*args: Any, **kwargs: Any) -> str:
                raise RuntimeError("AI down")

            chat_route.ask_ai = failing_ai
            r_fail = client.post("/api/chat", data={"message": "впади", "history": "[]"})
            assert r_fail.status_code == 500
            assert store.usage[(TEST_USER_ID, period_key)] == 5

            # Активуємо Pro: 9 МБ файл дозволений, 26 МБ блокується
            chat_route.ask_ai = ok_ai
            now = datetime.now(UTC)
            store.subscriptions[TEST_USER_ID] = {
                "userId": TEST_USER_ID,
                "plan": "pro",
                "status": "active",
                "billingCycle": "monthly",
                "provider": "patreon",
                "currentPeriodStart": now,
                "currentPeriodEnd": now + timedelta(days=30),
                "cancelAtPeriodEnd": False,
            }
            r_file_pro = client.post(
                "/api/chat",
                data={"message": "9 мб ок", "history": "[]"},
                files={"document": ("notes.txt", big_free, "text/plain")},
            )
            assert r_file_pro.status_code == 200

            too_big_pro = b"x" * (26 * 1024 * 1024)
            r_file_pro_fail = client.post(
                "/api/chat",
                data={"message": "26 мб ні", "history": "[]"},
                files={"document": ("notes.txt", too_big_pro, "text/plain")},
            )
            assert r_file_pro_fail.status_code == 413
            assert r_file_pro_fail.json()["detail"]["max_mb"] == 25
    finally:
        chat_route.ask_ai = orig_ask


def test_patreon_webhook_signature_activation_idempotency_and_cancel(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    store = FakeBillingStore()
    store.install(monkeypatch)
    store.auth_emails["student@example.com"] = TEST_USER_ID
    monkeypatch.setenv("PATREON_WEBHOOK_SECRET", "patreon_secret_123")

    next_charge = (datetime.now(UTC) + timedelta(days=25)).isoformat()
    create_payload = {
        "data": {
            "id": "member-777",
            "type": "member",
            "attributes": {
                "email": "student@example.com",
                "patron_status": "active_patron",
                "currently_entitled_amount_cents": 499,
                "next_charge_date": next_charge,
            },
            "relationships": {
                "user": {"data": {"id": "patreon-u-99", "type": "user"}},
                "currently_entitled_tiers": {"data": [{"id": "tier-pro", "type": "tier"}]},
            },
        }
    }
    raw = json.dumps(create_payload).encode("utf-8")
    sig = hmac.new(b"patreon_secret_123", raw, hashlib.md5).hexdigest()

    with TestClient(main.app) as client:
        bad_res = client.post(
            "/api/billing/webhooks/patreon",
            content=raw,
            headers={"X-Patreon-Event": "members:pledge:create", "X-Patreon-Signature": "deadbeef"},
        )
        assert bad_res.status_code == 401

        ok_res = client.post(
            "/api/billing/webhooks/patreon",
            content=raw,
            headers={
                "X-Patreon-Event": "members:pledge:create",
                "X-Patreon-Signature": sig,
                "X-Patreon-Event-Id": "evt-p-1",
            },
        )
        assert ok_res.status_code == 200
        assert ok_res.json()["action"] == "activate"
        assert store.subscriptions[TEST_USER_ID]["plan"] == "pro"
        assert store.subscriptions[TEST_USER_ID]["provider"] == "patreon"

        # Повторний вебхук з тим самим ID ігнорується
        dup_res = client.post(
            "/api/billing/webhooks/patreon",
            content=raw,
            headers={
                "X-Patreon-Event": "members:pledge:create",
                "X-Patreon-Signature": sig,
                "X-Patreon-Event-Id": "evt-p-1",
            },
        )
        assert dup_res.status_code == 200
        assert dup_res.json()["duplicate"] is True

        # Видалення підписки з майбутньою датою next_charge -> cancel_at_period_end
        del_payload = {
            "data": {
                "id": "member-777",
                "type": "member",
                "attributes": {
                    "email": "student@example.com",
                    "patron_status": "former_patron",
                    "currently_entitled_amount_cents": 0,
                    "next_charge_date": next_charge,
                },
                "relationships": {
                    "user": {"data": {"id": "patreon-u-99", "type": "user"}},
                },
            }
        }
        del_raw = json.dumps(del_payload).encode("utf-8")
        del_sig = hmac.new(b"patreon_secret_123", del_raw, hashlib.md5).hexdigest()
        del_res = client.post(
            "/api/billing/webhooks/patreon",
            content=del_raw,
            headers={
                "X-Patreon-Event": "members:pledge:delete",
                "X-Patreon-Signature": del_sig,
                "X-Patreon-Event-Id": "evt-p-2",
            },
        )
        assert del_res.status_code == 200
        assert store.subscriptions[TEST_USER_ID]["cancelAtPeriodEnd"] is True


def test_patreon_entitlement_extraction(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("PATREON_PRO_TIER_ID", "pro-tier-499")
    identity = {
        "data": {
            "id": "pat-1",
            "attributes": {"email": "u@test.com", "full_name": "Student"},
        },
        "included": [
            {
                "id": "mem-1",
                "type": "member",
                "attributes": {
                    "patron_status": "active_patron",
                    "currently_entitled_amount_cents": 4499,
                    "next_charge_date": (datetime.now(UTC) + timedelta(days=360)).isoformat(),
                },
                "relationships": {
                    "currently_entitled_tiers": {"data": [{"id": "pro-tier-499", "type": "tier"}]},
                },
            }
        ],
    }
    ent = patreon_service.extract_pro_entitlement(identity)
    assert ent["isActive"] is True
    assert ent["billingCycle"] == "yearly"


def test_telegram_stars_webhook_and_cancel(monkeypatch: pytest.MonkeyPatch) -> None:
    store = FakeBillingStore()
    store.install(monkeypatch)
    monkeypatch.setenv("TELEGRAM_BOT_TOKEN", "123456:FAKE_TOKEN")
    monkeypatch.setenv("TELEGRAM_WEBHOOK_SECRET", "tg_secret_xyz")

    answered: list[tuple[str, bool]] = []
    canceled_calls: list[tuple[int, str]] = []

    async def fake_answer(query_id: str, ok: bool, error_message: str | None = None) -> None:
        answered.append((query_id, ok))

    async def fake_cancel(tg_uid: int, charge_id: str) -> bool:
        canceled_calls.append((tg_uid, charge_id))
        return True

    monkeypatch.setattr(billing_service, "answer_pre_checkout_query", fake_answer)
    monkeypatch.setattr(billing_service, "cancel_telegram_star_subscription", fake_cancel)

    signed_payload = sign_state({"uid": TEST_USER_ID, "p": "tg_pro"}, ttl_sec=3600)
    exp_ts = int((datetime.now(UTC) + timedelta(days=30)).timestamp())

    with TestClient(main.app) as client:
        # Невірний секрет -> 401
        r_unauth = client.post(
            "/api/billing/webhooks/telegram",
            json={"update_id": 1},
            headers={"X-Telegram-Bot-Api-Secret-Token": "wrong"},
        )
        assert r_unauth.status_code == 401

        # pre_checkout_query схвалюється
        r_pre = client.post(
            "/api/billing/webhooks/telegram",
            json={
                "update_id": 2,
                "pre_checkout_query": {
                    "id": "pq-1",
                    "currency": "XTR",
                    "total_amount": 250,
                    "invoice_payload": signed_payload,
                },
            },
            headers={"X-Telegram-Bot-Api-Secret-Token": "tg_secret_xyz"},
        )
        assert r_pre.status_code == 200
        assert answered == [("pq-1", True)]

        # successful_payment активує Pro
        sp_update = {
            "update_id": 3,
            "message": {
                "from": {"id": 987654321, "username": "anki_student"},
                "successful_payment": {
                    "currency": "XTR",
                    "total_amount": 250,
                    "invoice_payload": signed_payload,
                    "telegram_payment_charge_id": "tg_charge_1",
                    "subscription_expiration_date": exp_ts,
                },
            },
        }
        r_sp = client.post(
            "/api/billing/webhooks/telegram",
            json=sp_update,
            headers={"X-Telegram-Bot-Api-Secret-Token": "tg_secret_xyz"},
        )
        assert r_sp.status_code == 200
        assert store.subscriptions[TEST_USER_ID]["plan"] == "pro"
        assert store.subscriptions[TEST_USER_ID]["provider"] == "telegram_stars"

        # Ідемпотентність
        r_sp_dup = client.post(
            "/api/billing/webhooks/telegram",
            json=sp_update,
            headers={"X-Telegram-Bot-Api-Secret-Token": "tg_secret_xyz"},
        )
        assert r_sp_dup.json()["duplicate"] is True

        # Статус білінгу показує Pro
        r_status = client.get("/api/billing/status")
        assert r_status.status_code == 200
        st = r_status.json()
        assert st["plan"] == "pro"
        assert st["generationsLimit"] == 500
        assert st["maxUploadMb"] == 25
        assert st["providers"]["telegramConnected"] is True

        # Скасування автопродовження через API
        r_cancel = client.post("/api/billing/cancel")
        assert r_cancel.status_code == 200
        assert r_cancel.json()["cancelAtPeriodEnd"] is True
        assert canceled_calls == [(987654321, "tg_charge_1")]

        # Повернення платежу (refunded_payment) знижує до Free
        r_rf = client.post(
            "/api/billing/webhooks/telegram",
            json={
                "update_id": 4,
                "message": {
                    "from": {"id": 987654321},
                    "refunded_payment": {
                        "currency": "XTR",
                        "total_amount": 250,
                        "invoice_payload": signed_payload,
                        "telegram_payment_charge_id": "tg_charge_1",
                    },
                },
            },
            headers={"X-Telegram-Bot-Api-Secret-Token": "tg_secret_xyz"},
        )
        assert r_rf.status_code == 200
        assert store.subscriptions[TEST_USER_ID]["plan"] == "free"
        assert store.subscriptions[TEST_USER_ID]["status"] == "expired"
