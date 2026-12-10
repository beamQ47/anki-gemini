"""Автотести команд Telegram-бота, сповіщень про оплату та перевірки webhook-секрету."""

from __future__ import annotations

import os
import sys
from contextlib import asynccontextmanager
from datetime import UTC, datetime, timedelta
from typing import Any

import httpx
import pytest
from fastapi.testclient import TestClient

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import db as database
import main
from services import billing as billing_service
from services import telegram_bot
from services.payments.signing import sign_compact_uid, sign_state
from services.payments.telegram_stars import (
    create_stars_invoice_link,
    verify_telegram_invoice_payload,
)

TEST_USER_ID = "11111111-1111-4111-8111-111111111111"


@pytest.fixture(autouse=True)
def _reset_bot_runtime_caches() -> None:
    telegram_bot.clear_runtime_caches()


class _FakeBillingStore:
    """Мінімальний in-memory замінник Postgres-функцій білінгу для тестів бота."""

    def __init__(self) -> None:
        self.subscriptions: dict[str, dict[str, Any]] = {}
        self.payment_events: set[tuple[str, str]] = set()
        self.provider_links: dict[tuple[str, str], dict[str, Any]] = {}
        self.telegram_langs: dict[str, str] = {}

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
        monkeypatch.setattr(database, "record_payment_event", self.record_payment_event)
        monkeypatch.setattr(database, "upsert_provider_link", self.upsert_provider_link)
        monkeypatch.setattr(
            database,
            "find_user_id_by_provider_link",
            self.find_user_id_by_provider_link,
        )
        monkeypatch.setattr(database, "get_telegram_user_lang", self.get_telegram_user_lang)
        monkeypatch.setattr(database, "set_telegram_user_lang", self.set_telegram_user_lang)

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
            "providerSubscriptionId": provider_subscription_id
            or prev.get("providerSubscriptionId"),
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

    async def find_user_id_by_provider_link(
        self,
        provider: str,
        external_user_id: str,
    ) -> str | None:
        for (uid, prov), link in self.provider_links.items():
            if prov == provider and link["externalUserId"] == str(external_user_id):
                return uid
        return None

    async def get_telegram_user_lang(self, telegram_user_id: str) -> str | None:
        return self.telegram_langs.get(str(telegram_user_id))

    async def set_telegram_user_lang(self, telegram_user_id: str, language: str) -> None:
        self.telegram_langs[str(telegram_user_id)] = str(language)


def _capture_sent_messages(monkeypatch: pytest.MonkeyPatch) -> list[dict[str, Any]]:
    sent: list[dict[str, Any]] = []

    async def fake_send_message(
        chat_id: int | str,
        text: str,
        *,
        parse_mode: str = "HTML",
        reply_markup: dict[str, Any] | None = None,
        disable_web_page_preview: bool = True,
    ) -> bool:
        sent.append(
            {
                "chat_id": chat_id,
                "text": text,
                "parse_mode": parse_mode,
                "reply_markup": reply_markup,
                "disable_web_page_preview": disable_web_page_preview,
            }
        )
        return True

    monkeypatch.setattr(telegram_bot, "send_message", fake_send_message)
    return sent


def _post_update(
    client: TestClient,
    payload: dict[str, Any],
    *,
    secret: str = "tg_secret_bot",
):
    return client.post(
        "/api/billing/webhooks/telegram",
        json=payload,
        headers={"X-Telegram-Bot-Api-Secret-Token": secret},
    )


def test_bot_webhook_rejects_invalid_secret(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("TELEGRAM_WEBHOOK_SECRET", "tg_secret_bot")
    with TestClient(main.app) as client:
        resp = _post_update(client, {"update_id": 100}, secret="wrong_secret")
        assert resp.status_code == 401


def test_bot_start_and_help_commands(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("TELEGRAM_BOT_TOKEN", "123:TOKEN")
    monkeypatch.setenv("TELEGRAM_WEBHOOK_SECRET", "tg_secret_bot")
    monkeypatch.setenv("FRONTEND_APP_URL", "https://example.com/app/")
    sent = _capture_sent_messages(monkeypatch)

    with TestClient(main.app) as client:
        r_start = _post_update(
            client,
            {
                "update_id": 101,
                "message": {
                    "chat": {"id": 555001, "type": "private"},
                    "from": {"id": 555001, "username": "alice"},
                    "text": "/start",
                },
            },
        )
        assert r_start.status_code == 200
        assert r_start.json() == {"ok": True, "type": "command", "command": "start"}

        r_start_mention = _post_update(
            client,
            {
                "update_id": 102,
                "message": {
                    "chat": {"id": 555001, "type": "private"},
                    "from": {"id": 555001, "username": "alice"},
                    "text": "/start@AnkiWorkspaceBot ref_42",
                },
            },
        )
        assert r_start_mention.status_code == 200
        assert r_start_mention.json()["command"] == "start"

        r_help = _post_update(
            client,
            {
                "update_id": 103,
                "message": {
                    "chat": {"id": 555001, "type": "private"},
                    "from": {"id": 555001, "username": "alice"},
                    "text": "/help",
                },
            },
        )
        assert r_help.status_code == 200
        assert r_help.json()["command"] == "help"

    assert len(sent) == 3
    for idx in (0, 1):
        msg = sent[idx]
        assert msg["chat_id"] == 555001
        assert "Welcome to Anki AI Workspace!" in msg["text"]
        assert "30" in msg["text"]
        assert "500" in msg["text"]
        assert "250" in msg["text"]
        assert msg["reply_markup"] == {
            "inline_keyboard": [
                [{"text": "🚀 Open Anki AI Workspace", "url": "https://example.com/app"}],
                [
                    {"text": "✅ 🇬🇧 English", "callback_data": "lang:start:en"},
                    {"text": "🇺🇦 Українська", "callback_data": "lang:start:uk"},
                ],
            ]
        }

    help_msg = sent[2]
    assert "/start" in help_msg["text"]
    assert "/status" in help_msg["text"]
    assert "/paysupport" in help_msg["text"]
    assert "/terms" in help_msg["text"]
    assert "/privacy" in help_msg["text"]
    assert "/language" in help_msg["text"]


def test_bot_privacy_command_and_public_legal_routes(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("TELEGRAM_BOT_TOKEN", "123:TOKEN")
    monkeypatch.setenv("TELEGRAM_WEBHOOK_SECRET", "tg_secret_bot")
    monkeypatch.setenv("FRONTEND_APP_URL", "https://example.com/app/")
    monkeypatch.setenv("TELEGRAM_SUPPORT_CONTACT", "@anki_support")
    sent = _capture_sent_messages(monkeypatch)

    assert any(c.get("command") == "privacy" for c in telegram_bot.BOT_COMMANDS)
    assert any(c.get("command") == "language" for c in telegram_bot.BOT_COMMANDS)

    with TestClient(main.app) as client:
        r_privacy_cmd = _post_update(
            client,
            {
                "update_id": 1061,
                "message": {
                    "chat": {"id": 778, "type": "private"},
                    "from": {"id": 778},
                    "text": "/privacy",
                },
            },
        )
        assert r_privacy_cmd.status_code == 200
        assert r_privacy_cmd.json() == {"ok": True, "type": "command", "command": "privacy"}

        r_privacy_page = client.get("/privacy")
        assert r_privacy_page.status_code == 200
        assert "text/html" in r_privacy_page.headers.get("content-type", "")
        assert r_privacy_page.headers.get("x-content-type-options") == "nosniff"
        assert r_privacy_page.headers.get("x-frame-options") == "DENY"
        assert r_privacy_page.headers.get("referrer-policy") == "strict-origin-when-cross-origin"
        assert "permissions-policy" in r_privacy_page.headers

        r_terms_page = client.get("/terms")
        assert r_terms_page.status_code == 200
        assert "text/html" in r_terms_page.headers.get("content-type", "")

    assert len(sent) == 1
    assert "https://example.com/app/privacy" in sent[0]["text"]
    assert "@anki_support" in sent[0]["text"]
    assert sent[0]["reply_markup"] == {
        "inline_keyboard": [
            [{"text": "🚀 Open Anki AI Workspace", "url": "https://example.com/app"}]
        ]
    }


def test_bot_paysupport_and_terms_commands(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("TELEGRAM_BOT_TOKEN", "123:TOKEN")
    monkeypatch.setenv("TELEGRAM_WEBHOOK_SECRET", "tg_secret_bot")
    monkeypatch.setenv("TELEGRAM_PRO_STARS_AMOUNT", "300")
    monkeypatch.delenv("TELEGRAM_SUPPORT_CONTACT", raising=False)
    sent = _capture_sent_messages(monkeypatch)

    with TestClient(main.app) as client:
        r_ps_default = _post_update(
            client,
            {
                "update_id": 104,
                "message": {
                    "chat": {"id": 777, "type": "private"},
                    "from": {"id": 777},
                    "text": "/paysupport",
                },
            },
        )
        assert r_ps_default.status_code == 200

        monkeypatch.setenv("TELEGRAM_SUPPORT_CONTACT", "@anki_support & <team>")
        r_ps_custom = _post_update(
            client,
            {
                "update_id": 105,
                "message": {
                    "chat": {"id": 777, "type": "private"},
                    "from": {"id": 777},
                    "text": "/paysupport",
                },
            },
        )
        assert r_ps_custom.status_code == 200

        r_terms = _post_update(
            client,
            {
                "update_id": 106,
                "message": {
                    "chat": {"id": 777, "type": "private"},
                    "from": {"id": 777},
                    "text": "/terms",
                },
            },
        )
        assert r_terms.status_code == 200

    assert len(sent) == 3
    assert "Telegram Stars" in sent[0]["text"]
    assert "https://anki-ai-workspace.onrender.com" in sent[0]["text"]
    assert "@anki_support &amp; &lt;team&gt;" in sent[1]["text"]
    assert "300 Telegram Stars" in sent[2]["text"]
    assert "500" in sent[2]["text"]


@pytest.mark.anyio
async def test_bot_status_command_states(monkeypatch: pytest.MonkeyPatch) -> None:
    store = _FakeBillingStore()
    store.install(monkeypatch)
    monkeypatch.setenv("TELEGRAM_BOT_TOKEN", "123:TOKEN")
    monkeypatch.setenv("TELEGRAM_WEBHOOK_SECRET", "tg_secret_bot")
    sent = _capture_sent_messages(monkeypatch)

    with TestClient(main.app) as client:
        # 1. Не прив'язаний Telegram акаунт
        r_unlinked = _post_update(
            client,
            {
                "update_id": 107,
                "message": {
                    "chat": {"id": 888001, "type": "private"},
                    "from": {"id": 888001},
                    "text": "/status",
                },
            },
        )
        assert r_unlinked.status_code == 200
        assert "not linked to Anki AI Workspace yet" in sent[0]["text"]

        # 2. Активна Pro-підписка
        await store.upsert_provider_link(
            user_id=TEST_USER_ID,
            provider="telegram_stars",
            external_user_id="888001",
            external_username="pro_user",
        )
        exp = datetime.now(UTC) + timedelta(days=20)
        await store.upsert_subscription(
            TEST_USER_ID,
            plan="pro",
            status="active",
            billing_cycle="monthly",
            provider="telegram_stars",
            provider_customer_id="888001",
            provider_subscription_id="charge_abc",
            current_period_start=datetime.now(UTC) - timedelta(days=10),
            current_period_end=exp,
            cancel_at_period_end=False,
        )

        r_active = _post_update(
            client,
            {
                "update_id": 108,
                "message": {
                    "chat": {"id": 888001, "type": "private"},
                    "from": {"id": 888001},
                    "text": "/status",
                },
            },
        )
        assert r_active.status_code == 200
        assert "Pro ✅" in sent[1]["text"]
        assert exp.strftime("%b %d, %Y") in sent[1]["text"]
        assert "Auto-renewal is <b>active</b>" in sent[1]["text"]

        # 3. Pro зі скасованим автопродовженням
        await store.set_subscription_cancel_at_period_end(TEST_USER_ID, True)
        r_canceled = _post_update(
            client,
            {
                "update_id": 109,
                "message": {
                    "chat": {"id": 888001, "type": "private"},
                    "from": {"id": 888001},
                    "text": "/status",
                },
            },
        )
        assert r_canceled.status_code == 200
        assert "Pro ✅" in sent[2]["text"]
        assert "Auto-renewal is <b>disabled</b>" in sent[2]["text"]


def test_bot_plain_text_private_vs_group(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("TELEGRAM_BOT_TOKEN", "123:TOKEN")
    monkeypatch.setenv("TELEGRAM_WEBHOOK_SECRET", "tg_secret_bot")
    sent = _capture_sent_messages(monkeypatch)

    with TestClient(main.app) as client:
        r_priv = _post_update(
            client,
            {
                "update_id": 110,
                "message": {
                    "chat": {"id": 3001, "type": "private"},
                    "from": {"id": 3001},
                    "text": "привіт",
                },
            },
        )
        assert r_priv.status_code == 200
        assert r_priv.json() == {"ok": True, "type": "fallback"}

        r_grp = _post_update(
            client,
            {
                "update_id": 111,
                "message": {
                    "chat": {"id": -100999, "type": "supergroup"},
                    "from": {"id": 3001},
                    "text": "звичайне повідомлення у групі",
                },
            },
        )
        assert r_grp.status_code == 200
        assert r_grp.json() == {"ok": True, "ignored": True}

    assert len(sent) == 1
    assert sent[0]["chat_id"] == 3001
    assert "/start" in sent[0]["text"]


def test_bot_payment_notifications(monkeypatch: pytest.MonkeyPatch) -> None:
    store = _FakeBillingStore()
    store.install(monkeypatch)
    monkeypatch.setenv("TELEGRAM_BOT_TOKEN", "123:TOKEN")
    monkeypatch.setenv("TELEGRAM_WEBHOOK_SECRET", "tg_secret_bot")
    sent = _capture_sent_messages(monkeypatch)

    signed_payload = sign_state({"uid": TEST_USER_ID, "p": "tg_pro"}, ttl_sec=3600)
    exp = datetime.now(UTC) + timedelta(days=30)
    exp_ts = int(exp.timestamp())

    with TestClient(main.app) as client:
        r_sp = _post_update(
            client,
            {
                "update_id": 112,
                "message": {
                    "chat": {"id": 99001, "type": "private"},
                    "from": {"id": 99001, "username": "payer"},
                    "successful_payment": {
                        "currency": "XTR",
                        "total_amount": 250,
                        "invoice_payload": signed_payload,
                        "telegram_payment_charge_id": "tg_charge_bot_1",
                        "subscription_expiration_date": exp_ts,
                    },
                },
            },
        )
        assert r_sp.status_code == 200
        assert r_sp.json()["type"] == "successful_payment"

        r_rf = _post_update(
            client,
            {
                "update_id": 113,
                "message": {
                    "chat": {"id": 99001, "type": "private"},
                    "from": {"id": 99001, "username": "payer"},
                    "refunded_payment": {
                        "currency": "XTR",
                        "total_amount": 250,
                        "invoice_payload": signed_payload,
                        "telegram_payment_charge_id": "tg_charge_bot_1",
                    },
                },
            },
        )
        assert r_rf.status_code == 200
        assert r_rf.json()["type"] == "refunded_payment"

    assert len(sent) == 2
    assert "Payment successful! Pro activated ✅" in sent[0]["text"]
    assert datetime.fromtimestamp(exp_ts, tz=UTC).strftime("%b %d, %Y") in sent[0]["text"]
    assert sent[0]["reply_markup"] is not None
    assert "Payment refunded" in sent[1]["text"]


def test_compact_invoice_payload_length_and_verification(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("TELEGRAM_BOT_TOKEN", "123:SECRET_TOKEN")
    payload = sign_compact_uid(TEST_USER_ID, prefix="tg1")
    assert len(payload.encode("utf-8")) <= 128
    assert verify_telegram_invoice_payload(payload) == TEST_USER_ID
    tampered_uid = payload.replace(TEST_USER_ID, "22222222-2222-4222-8222-222222222222")
    assert verify_telegram_invoice_payload(tampered_uid) is None
    prefix, uid, sig = payload.split(".", 2)
    tampered_sig = f"{prefix}.{uid}.{'A' if sig[0] != 'A' else 'B'}{sig[1:]}"
    assert verify_telegram_invoice_payload(tampered_sig) is None

    legacy = sign_state({"uid": TEST_USER_ID, "p": "tg_pro"}, ttl_sec=3600)
    assert verify_telegram_invoice_payload(legacy) == TEST_USER_ID


@pytest.mark.anyio
async def test_create_stars_invoice_link_redacts_token_on_error(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    fake_token = "99999999:SUPER_SECRET_TOKEN_XYZ"
    monkeypatch.setenv("TELEGRAM_BOT_TOKEN", fake_token)

    async def fake_post(
        self: httpx.AsyncClient,
        url: str,
        *,
        json: dict[str, Any] | None = None,
    ) -> httpx.Response:
        return httpx.Response(
            status_code=400,
            json={
                "ok": False,
                "error_code": 400,
                "description": "Bad Request: INVOICE_PAYLOAD_INVALID",
            },
            request=httpx.Request("POST", url),
        )

    monkeypatch.setattr(httpx.AsyncClient, "post", fake_post)

    with pytest.raises(ValueError) as exc_info:
        await create_stars_invoice_link(TEST_USER_ID)

    msg = str(exc_info.value)
    assert "INVOICE_PAYLOAD_INVALID" in msg
    assert fake_token not in msg


def test_compact_payload_precheckout_and_payment_webhook(monkeypatch: pytest.MonkeyPatch) -> None:
    store = _FakeBillingStore()
    store.install(monkeypatch)
    monkeypatch.setenv("TELEGRAM_BOT_TOKEN", "123:TOKEN")
    monkeypatch.setenv("TELEGRAM_WEBHOOK_SECRET", "tg_secret_bot")
    sent = _capture_sent_messages(monkeypatch)

    answered: list[tuple[str, bool]] = []

    async def fake_answer(query_id: str, ok: bool, error_message: str | None = None) -> None:
        answered.append((query_id, ok))

    monkeypatch.setattr(billing_service, "answer_pre_checkout_query", fake_answer)

    compact_payload = sign_compact_uid(TEST_USER_ID, prefix="tg1")
    with TestClient(main.app) as client:
        r_pre = _post_update(
            client,
            {
                "update_id": 114,
                "pre_checkout_query": {
                    "id": "pq_compact_1",
                    "currency": "XTR",
                    "total_amount": 250,
                    "invoice_payload": compact_payload,
                },
            },
        )
        assert r_pre.status_code == 200
        assert r_pre.json() == {"ok": True, "type": "pre_checkout_query", "approved": True}
        assert answered == [("pq_compact_1", True)]

        r_sp = _post_update(
            client,
            {
                "update_id": 115,
                "message": {
                    "chat": {"id": 99002, "type": "private"},
                    "from": {"id": 99002, "username": "compact_payer"},
                    "successful_payment": {
                        "currency": "XTR",
                        "total_amount": 250,
                        "invoice_payload": compact_payload,
                        "telegram_payment_charge_id": "tg_charge_compact_1",
                    },
                },
            },
        )
        assert r_sp.status_code == 200
        assert r_sp.json()["type"] == "successful_payment"
        assert store.subscriptions[TEST_USER_ID]["plan"] == "pro"

    assert len(sent) == 1
    assert "Payment successful! Pro activated ✅" in sent[0]["text"]


def test_stars_amount_validation_and_relinking(monkeypatch: pytest.MonkeyPatch) -> None:
    store = _FakeBillingStore()
    store.install(monkeypatch)
    monkeypatch.setenv("TELEGRAM_BOT_TOKEN", "123:TOKEN")
    monkeypatch.setenv("TELEGRAM_WEBHOOK_SECRET", "tg_secret_bot")
    monkeypatch.setenv("TELEGRAM_PRO_STARS_AMOUNT", "250")
    _capture_sent_messages(monkeypatch)

    answered: list[tuple[str, bool, str | None]] = []

    async def fake_answer(query_id: str, ok: bool, error_message: str | None = None) -> None:
        answered.append((query_id, ok, error_message))

    monkeypatch.setattr(billing_service, "answer_pre_checkout_query", fake_answer)

    second_user_id = "22222222-2222-4222-8222-222222222222"
    payload_u1 = sign_compact_uid(TEST_USER_ID, prefix="tg1")
    payload_u2 = sign_compact_uid(second_user_id, prefix="tg1")

    with TestClient(main.app) as client:
        # 1. Занижена сума в pre_checkout_query відхиляється
        r_low_pq = _post_update(
            client,
            {
                "update_id": 201,
                "pre_checkout_query": {
                    "id": "pq_low",
                    "currency": "XTR",
                    "total_amount": 1,
                    "invoice_payload": payload_u1,
                },
            },
        )
        assert r_low_pq.status_code == 200
        assert r_low_pq.json()["approved"] is False
        assert answered[-1][0] == "pq_low"
        assert answered[-1][1] is False

        # 2. Занижена сума в successful_payment не видає Pro
        r_low_sp = _post_update(
            client,
            {
                "update_id": 202,
                "message": {
                    "chat": {"id": 99100, "type": "private"},
                    "from": {"id": 99100, "username": "cheaper"},
                    "successful_payment": {
                        "currency": "XTR",
                        "total_amount": 1,
                        "invoice_payload": payload_u1,
                        "telegram_payment_charge_id": "tg_charge_low",
                    },
                },
            },
        )
        assert r_low_sp.status_code == 200
        assert r_low_sp.json()["ignored"] is True
        assert TEST_USER_ID not in store.subscriptions

        # 3. Коректна оплата u1 і повторна оплата тим самим Telegram-акаунтом для u2
        r_u1 = _post_update(
            client,
            {
                "update_id": 203,
                "message": {
                    "chat": {"id": 99100, "type": "private"},
                    "from": {"id": 99100, "username": "payer"},
                    "successful_payment": {
                        "currency": "XTR",
                        "total_amount": 250,
                        "invoice_payload": payload_u1,
                        "telegram_payment_charge_id": "tg_charge_u1",
                    },
                },
            },
        )
        assert r_u1.status_code == 200
        assert store.subscriptions[TEST_USER_ID]["plan"] == "pro"

        r_u2 = _post_update(
            client,
            {
                "update_id": 204,
                "message": {
                    "chat": {"id": 99100, "type": "private"},
                    "from": {"id": 99100, "username": "payer"},
                    "successful_payment": {
                        "currency": "XTR",
                        "total_amount": 250,
                        "invoice_payload": payload_u2,
                        "telegram_payment_charge_id": "tg_charge_u2",
                    },
                },
            },
        )
        assert r_u2.status_code == 200
        assert store.subscriptions[second_user_id]["plan"] == "pro"
        assert (TEST_USER_ID, "telegram_stars") not in store.provider_links
        assert store.provider_links[(second_user_id, "telegram_stars")]["externalUserId"] == "99100"


@pytest.mark.anyio
async def test_refund_does_not_downgrade_patreon_and_cancel_error_handling(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    store = _FakeBillingStore()
    store.install(monkeypatch)
    monkeypatch.setenv("TELEGRAM_BOT_TOKEN", "123:TOKEN")
    monkeypatch.setenv("TELEGRAM_WEBHOOK_SECRET", "tg_secret_bot")
    sent = _capture_sent_messages(monkeypatch)

    await store.upsert_subscription(
        TEST_USER_ID,
        plan="pro",
        status="active",
        billing_cycle="monthly",
        provider="patreon",
        provider_customer_id="pat_1",
        provider_subscription_id="mem_1",
        current_period_start=datetime.now(UTC),
        current_period_end=datetime.now(UTC) + timedelta(days=30),
        cancel_at_period_end=False,
    )

    with TestClient(main.app) as client:
        r_rf = _post_update(
            client,
            {
                "update_id": 205,
                "message": {
                    "chat": {"id": 99200, "type": "private"},
                    "from": {"id": 99200},
                    "refunded_payment": {
                        "currency": "XTR",
                        "total_amount": 250,
                        "invoice_payload": sign_compact_uid(TEST_USER_ID, prefix="tg1"),
                        "telegram_payment_charge_id": "tg_charge_old",
                    },
                },
            },
        )
        assert r_rf.status_code == 200
        assert store.subscriptions[TEST_USER_ID]["plan"] == "pro"
        assert store.subscriptions[TEST_USER_ID]["provider"] == "patreon"
        assert sent == []

    # Перевіряємо обробку помилок cancel_user_subscription для Telegram Stars
    await store.upsert_subscription(
        TEST_USER_ID,
        plan="pro",
        status="active",
        billing_cycle="monthly",
        provider="telegram_stars",
        provider_customer_id="99200",
        provider_subscription_id="tg_charge_active",
        current_period_start=datetime.now(UTC),
        current_period_end=datetime.now(UTC) + timedelta(days=30),
        cancel_at_period_end=False,
    )

    async def fail_network(tg_uid: int, charge_id: str) -> bool:
        raise ValueError("Telegram editUserStarSubscription failed (500): Internal Error")

    monkeypatch.setattr(billing_service, "cancel_telegram_star_subscription", fail_network)
    with pytest.raises(billing_service.HTTPException) as exc_info:
        await billing_service.cancel_user_subscription(TEST_USER_ID)
    assert exc_info.value.status_code == 502

    async def already_canceled(tg_uid: int, charge_id: str) -> bool:
        raise ValueError(
            "Telegram editUserStarSubscription failed (400): Bad Request: SUBSCRIPTION_ALREADY_CANCELED"
        )

    monkeypatch.setattr(billing_service, "cancel_telegram_star_subscription", already_canceled)
    res = await billing_service.cancel_user_subscription(TEST_USER_ID)
    assert res["canceled"] is True
    assert res["cancelAtPeriodEnd"] is True
    assert store.subscriptions[TEST_USER_ID]["cancelAtPeriodEnd"] is True


@pytest.mark.anyio
async def test_bot_english_commands_status_and_notifications(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    store = _FakeBillingStore()
    store.install(monkeypatch)
    monkeypatch.setenv("TELEGRAM_BOT_TOKEN", "123:TOKEN")
    monkeypatch.setenv("TELEGRAM_WEBHOOK_SECRET", "tg_secret_bot")
    monkeypatch.setenv("TELEGRAM_SUPPORT_CONTACT", "@anki_en_support")
    sent = _capture_sent_messages(monkeypatch)

    answered: list[tuple[str, bool, str | None]] = []

    async def fake_answer(query_id: str, ok: bool, error_message: str | None = None) -> None:
        answered.append((query_id, ok, error_message))

    monkeypatch.setattr(billing_service, "answer_pre_checkout_query", fake_answer)

    with TestClient(main.app) as client:
        for idx, cmd_text, lang_code in (
            (301, "/start", "en"),
            (302, "/help", "en-US"),
            (303, "/paysupport", "de"),
            (304, "/terms", "en"),
            (305, "/privacy", "en"),
            (306, "/status", "en"),
            (307, "hello", "en"),
        ):
            r = _post_update(
                client,
                {
                    "update_id": idx,
                    "message": {
                        "chat": {"id": 44001, "type": "private"},
                        "from": {"id": 44001, "language_code": lang_code},
                        "text": cmd_text,
                    },
                },
            )
            assert r.status_code == 200

        # Active & canceled Pro status in English
        await store.upsert_provider_link(
            user_id=TEST_USER_ID,
            provider="telegram_stars",
            external_user_id="44001",
            external_username="en_user",
        )
        exp = datetime(2027, 1, 15, 12, 0, tzinfo=UTC)
        await store.upsert_subscription(
            TEST_USER_ID,
            plan="pro",
            status="active",
            billing_cycle="monthly",
            provider="telegram_stars",
            provider_customer_id="44001",
            provider_subscription_id="charge_en_1",
            current_period_start=datetime(2026, 12, 16, 12, 0, tzinfo=UTC),
            current_period_end=exp,
            cancel_at_period_end=False,
        )
        r_pro = _post_update(
            client,
            {
                "update_id": 308,
                "message": {
                    "chat": {"id": 44001, "type": "private"},
                    "from": {"id": 44001, "language_code": "en"},
                    "text": "/status",
                },
            },
        )
        assert r_pro.status_code == 200

        await store.set_subscription_cancel_at_period_end(TEST_USER_ID, True)
        r_canceled = _post_update(
            client,
            {
                "update_id": 309,
                "message": {
                    "chat": {"id": 44001, "type": "private"},
                    "from": {"id": 44001, "language_code": "en"},
                    "text": "/status",
                },
            },
        )
        assert r_canceled.status_code == 200

        # pre_checkout_query error in English
        compact_payload = sign_compact_uid(TEST_USER_ID, prefix="tg1")
        r_low_pq = _post_update(
            client,
            {
                "update_id": 310,
                "pre_checkout_query": {
                    "id": "pq_en_low",
                    "from": {"id": 44001, "language_code": "en"},
                    "currency": "XTR",
                    "total_amount": 1,
                    "invoice_payload": compact_payload,
                },
            },
        )
        assert r_low_pq.status_code == 200
        assert r_low_pq.json()["approved"] is False

        # successful_payment & refunded_payment notifications in English
        r_sp = _post_update(
            client,
            {
                "update_id": 311,
                "message": {
                    "chat": {"id": 44001, "type": "private"},
                    "from": {"id": 44001, "language_code": "en"},
                    "successful_payment": {
                        "currency": "XTR",
                        "total_amount": 250,
                        "invoice_payload": compact_payload,
                        "telegram_payment_charge_id": "tg_charge_en_1",
                        "subscription_expiration_date": int(exp.timestamp()),
                    },
                },
            },
        )
        assert r_sp.status_code == 200

        r_rf = _post_update(
            client,
            {
                "update_id": 312,
                "message": {
                    "chat": {"id": 44001, "type": "private"},
                    "from": {"id": 44001, "language_code": "en"},
                    "refunded_payment": {
                        "currency": "XTR",
                        "total_amount": 250,
                        "invoice_payload": compact_payload,
                        "telegram_payment_charge_id": "tg_charge_en_1",
                    },
                },
            },
        )
        assert r_rf.status_code == 200

    assert "Welcome to Anki AI Workspace!" in sent[0]["text"]
    assert sent[0]["reply_markup"] == {
        "inline_keyboard": [
            [{"text": "🚀 Open Anki AI Workspace", "url": telegram_bot.get_app_url()}],
            [
                {"text": "✅ 🇬🇧 English", "callback_data": "lang:start:en"},
                {"text": "🇺🇦 Українська", "callback_data": "lang:start:uk"},
            ],
        ]
    }
    assert "Bot commands reference" in sent[1]["text"]
    assert "Payment Support (Telegram Stars)" in sent[2]["text"]
    assert "@anki_en_support" in sent[2]["text"]
    assert "Terms of Service" in sent[3]["text"]
    assert "Privacy Policy" in sent[4]["text"]
    assert "not linked to Anki AI Workspace yet" in sent[5]["text"]
    assert "Use /start, /status" in sent[6]["text"]
    assert "Subscription Status: Pro ✅" in sent[7]["text"]
    assert "Jan 15, 2027" in sent[7]["text"]
    assert "Auto-renewal is <b>active</b>" in sent[7]["text"]
    assert "Auto-renewal is <b>disabled</b>" in sent[8]["text"]
    assert "Payment amount does not match" in (answered[-1][2] or "")
    assert "Payment successful! Pro activated ✅" in sent[9]["text"]
    assert "Jan 15, 2027" in sent[9]["text"]
    assert "Payment refunded" in sent[10]["text"]


@pytest.mark.anyio
async def test_english_invoice_and_multilang_commands(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("TELEGRAM_BOT_TOKEN", "123:EN_TOKEN")
    calls: list[tuple[str, dict[str, Any]]] = []

    async def fake_post(
        self: httpx.AsyncClient,
        url: str,
        *,
        json: dict[str, Any] | None = None,
    ) -> httpx.Response:
        method = url.rsplit("/", 1)[-1]
        calls.append((method, json or {}))
        result: Any = "https://t.me/$EN_INVOICE" if method == "createInvoiceLink" else True
        return httpx.Response(
            status_code=200,
            json={"ok": True, "result": result},
            request=httpx.Request("POST", url),
        )

    monkeypatch.setattr(httpx.AsyncClient, "post", fake_post)

    invoice_url = await create_stars_invoice_link(TEST_USER_ID, lang="en")
    assert invoice_url == "https://t.me/$EN_INVOICE"
    method, body = calls[0]
    assert method == "createInvoiceLink"
    assert body["title"] == "Anki AI Workspace Pro (30 days)"
    assert "500 AI generations per month" in body["description"]
    assert body["prices"] == [{"label": "Pro · 30 days", "amount": 250}]

    await telegram_bot.set_my_commands()
    cmd_calls = [c for c in calls if c[0] == "setMyCommands"]
    assert len(cmd_calls) == 2
    assert "language_code" not in cmd_calls[0][1]
    assert cmd_calls[0][1]["commands"] == telegram_bot.BOT_COMMANDS_EN
    assert cmd_calls[1][1]["language_code"] == "uk"
    assert cmd_calls[1][1]["commands"] == telegram_bot.BOT_COMMANDS_UK


@pytest.mark.anyio
async def test_bot_language_switch_start_and_command(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    store = _FakeBillingStore()
    store.install(monkeypatch)
    monkeypatch.setenv("TELEGRAM_BOT_TOKEN", "123:TOKEN")
    monkeypatch.setenv("TELEGRAM_WEBHOOK_SECRET", "tg_secret_bot")
    monkeypatch.setenv("FRONTEND_APP_URL", "https://example.com/app/")
    sent = _capture_sent_messages(monkeypatch)

    answered: list[tuple[str, str | None]] = []
    edited: list[dict[str, Any]] = []

    async def fake_answer_cb(cb_id: str, text: str | None = None) -> bool:
        answered.append((cb_id, text))
        return True

    async def fake_edit_msg(
        chat_id: int | str,
        message_id: int,
        text: str,
        *,
        parse_mode: str = "HTML",
        reply_markup: dict[str, Any] | None = None,
        disable_web_page_preview: bool = True,
    ) -> bool:
        edited.append(
            {
                "chat_id": chat_id,
                "message_id": message_id,
                "text": text,
                "reply_markup": reply_markup,
            }
        )
        return True

    monkeypatch.setattr(telegram_bot, "answer_callback_query", fake_answer_cb)
    monkeypatch.setattr(telegram_bot, "edit_message_text", fake_edit_msg)

    with TestClient(main.app) as client:
        # 1. Навіть якщо клієнт Telegram налаштований на 'uk', перший /start іде англійською з перемикачем мови
        r_start = _post_update(
            client,
            {
                "update_id": 401,
                "message": {
                    "chat": {"id": 66001, "type": "private"},
                    "from": {"id": 66001, "language_code": "uk"},
                    "text": "/start",
                },
            },
        )
        assert r_start.status_code == 200
        assert "Welcome to Anki AI Workspace!" in sent[0]["text"]
        assert sent[0]["reply_markup"]["inline_keyboard"][1] == [
            {"text": "✅ 🇬🇧 English", "callback_data": "lang:start:en"},
            {"text": "🇺🇦 Українська", "callback_data": "lang:start:uk"},
        ]

        # 2. Користувач натискає 🇺🇦 Українська прямо під /start
        r_cb_uk = _post_update(
            client,
            {
                "update_id": 402,
                "callback_query": {
                    "id": "cb_uk_1",
                    "from": {"id": 66001, "language_code": "uk"},
                    "data": "lang:start:uk",
                    "message": {
                        "message_id": 77,
                        "chat": {"id": 66001, "type": "private"},
                    },
                },
            },
        )
        assert r_cb_uk.status_code == 200
        assert r_cb_uk.json() == {
            "ok": True,
            "type": "callback_query",
            "action": "set_language",
            "lang": "uk",
        }
        assert store.telegram_langs["66001"] == "uk"
        assert answered[-1] == ("cb_uk_1", "Мову змінено на українську 🇺🇦")
        assert edited[-1]["message_id"] == 77
        assert "Вітаємо в Anki AI Workspace!" in edited[-1]["text"]
        assert edited[-1]["reply_markup"]["inline_keyboard"][1] == [
            {"text": "🇬🇧 English", "callback_data": "lang:start:en"},
            {"text": "✅ 🇺🇦 Українська", "callback_data": "lang:start:uk"},
        ]

        # 3. Наступні команди відповідають українською (збережена мова)
        r_status = _post_update(
            client,
            {
                "update_id": 403,
                "message": {
                    "chat": {"id": 66001, "type": "private"},
                    "from": {"id": 66001, "language_code": "uk"},
                    "text": "/status",
                },
            },
        )
        assert r_status.status_code == 200
        assert "ще не прив'язаний" in sent[1]["text"]

        # 4. Команда /language (і аліас /lang) відкриває вибір мови
        r_lang_cmd = _post_update(
            client,
            {
                "update_id": 404,
                "message": {
                    "chat": {"id": 66001, "type": "private"},
                    "from": {"id": 66001},
                    "text": "/language",
                },
            },
        )
        assert r_lang_cmd.status_code == 200
        assert r_lang_cmd.json() == {"ok": True, "type": "command", "command": "language"}
        assert "Оберіть бажану мову повідомлень бота" in sent[2]["text"]
        assert sent[2]["reply_markup"] == {
            "inline_keyboard": [
                [
                    {"text": "🇬🇧 English", "callback_data": "lang:menu:en"},
                    {"text": "✅ 🇺🇦 Українська", "callback_data": "lang:menu:uk"},
                ]
            ]
        }

        # 5. Перемикання назад на English через меню /language
        r_cb_en = _post_update(
            client,
            {
                "update_id": 405,
                "callback_query": {
                    "id": "cb_en_2",
                    "from": {"id": 66001},
                    "data": "lang:menu:en",
                    "message": {
                        "message_id": 88,
                        "chat": {"id": 66001, "type": "private"},
                    },
                },
            },
        )
        assert r_cb_en.status_code == 200
        assert store.telegram_langs["66001"] == "en"
        assert "Language changed to <b>English</b>" in edited[-1]["text"]

        r_help_en = _post_update(
            client,
            {
                "update_id": 406,
                "message": {
                    "chat": {"id": 66001, "type": "private"},
                    "from": {"id": 66001},
                    "text": "/help",
                },
            },
        )
        assert r_help_en.status_code == 200
        assert "Bot commands reference" in sent[3]["text"]
        assert "/language" in sent[3]["text"]


@pytest.mark.anyio
async def test_get_bot_url_env_and_get_me_and_billing_status(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    store = _FakeBillingStore()
    store.install(monkeypatch)
    monkeypatch.delenv("TELEGRAM_BOT_URL", raising=False)
    monkeypatch.setenv("TELEGRAM_BOT_USERNAME", "@AnkiHelperBot")
    assert await telegram_bot.get_bot_url() == "https://t.me/AnkiHelperBot"

    monkeypatch.delenv("TELEGRAM_BOT_USERNAME", raising=False)
    monkeypatch.setenv("TELEGRAM_BOT_TOKEN", "555:BOT_TOKEN")

    get_me_calls = 0

    async def fake_post(
        self: httpx.AsyncClient,
        url: str,
        *,
        json: dict[str, Any] | None = None,
    ) -> httpx.Response:
        nonlocal get_me_calls
        get_me_calls += 1
        return httpx.Response(
            status_code=200,
            json={"ok": True, "result": {"id": 555, "username": "ResolvedAnkiBot"}},
            request=httpx.Request("POST", url),
        )

    monkeypatch.setattr(httpx.AsyncClient, "post", fake_post)

    assert await telegram_bot.get_bot_url() == "https://t.me/ResolvedAnkiBot"
    status = await billing_service.get_billing_status(TEST_USER_ID)
    assert status["providers"]["telegramBotUrl"] == "https://t.me/ResolvedAnkiBot"
    assert get_me_calls == 1  # Повторний виклик використовує кешований username
