"""Утиліта налаштування Telegram-бота: генерація секрету, реєстрація webhook і команд."""

from __future__ import annotations

import argparse
import asyncio
import os
import secrets
import sys
from pathlib import Path
from typing import Any

from dotenv import load_dotenv

ROOT_DIR = Path(__file__).resolve().parent.parent
if str(ROOT_DIR) not in sys.path:
    sys.path.insert(0, str(ROOT_DIR))

from services import telegram_bot  # noqa: E402


def _default_base_url() -> str:
    raw = (os.getenv("FRONTEND_APP_URL") or "").strip().rstrip("/")
    if raw.startswith(("http://", "https://")):
        return raw
    return telegram_bot.DEFAULT_APP_URL


def _print_webhook_summary(info_resp: dict[str, Any]) -> None:
    result = info_resp.get("result")
    info = result if isinstance(result, dict) else {}
    url = str(info.get("url") or "—")
    pending = info.get("pending_update_count", 0)
    last_error = info.get("last_error_message")
    print(f"Webhook URL: {url}")
    print(f"Очікують обробки (pending): {pending}")
    if last_error:
        print(f"Остання помилка Telegram: {last_error}")


async def _cmd_status() -> int:
    if not (os.getenv("TELEGRAM_BOT_TOKEN") or "").strip():
        print("Помилка: не задано TELEGRAM_BOT_TOKEN у .env або змінних середовища.")
        return 1

    me_resp = await telegram_bot.get_me()
    me = me_resp.get("result")
    bot_info = me if isinstance(me, dict) else {}
    username = bot_info.get("username") or "—"
    first_name = bot_info.get("first_name") or "—"
    print(f"Бот: {first_name} (@{username})")

    info_resp = await telegram_bot.get_webhook_info()
    _print_webhook_summary(info_resp)
    return 0


async def _cmd_setup(base_url: str, secret: str, drop_pending: bool) -> int:
    token = (os.getenv("TELEGRAM_BOT_TOKEN") or "").strip()
    if not token:
        print("Помилка: не задано TELEGRAM_BOT_TOKEN у .env або змінних середовища.")
        return 1
    if not secret:
        print(
            "Помилка: не задано TELEGRAM_WEBHOOK_SECRET. "
            "Згенеруйте його командою `python scripts/setup_telegram_bot.py generate-secret` "
            "або передайте через --secret."
        )
        return 1

    clean_base = base_url.strip().rstrip("/")
    if not clean_base.startswith("https://"):
        print("Помилка: Telegram вимагає HTTPS для webhook URL (наприклад https://anki-ai-workspace.onrender.com).")
        return 1

    webhook_url = f"{clean_base}/api/billing/webhooks/telegram"
    await telegram_bot.set_webhook(
        webhook_url,
        secret,
        drop_pending_updates=drop_pending,
    )
    await telegram_bot.set_my_commands()

    print("Webhook і меню команд Telegram-бота успішно налаштовано.")
    info_resp = await telegram_bot.get_webhook_info()
    _print_webhook_summary(info_resp)
    return 0


async def _cmd_delete_webhook(drop_pending: bool) -> int:
    if not (os.getenv("TELEGRAM_BOT_TOKEN") or "").strip():
        print("Помилка: не задано TELEGRAM_BOT_TOKEN у .env або змінних середовища.")
        return 1

    await telegram_bot.delete_webhook(drop_pending_updates=drop_pending)
    print("Webhook Telegram-бота видалено.")
    return 0


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        description="Налаштування Telegram-бота Anki AI Workspace (webhook, команди, секрет)."
    )
    sub = parser.add_subparsers(dest="command", required=True)

    sub.add_parser(
        "generate-secret",
        help="Згенерувати випадковий TELEGRAM_WEBHOOK_SECRET.",
    )
    sub.add_parser(
        "status",
        help="Перевірити профіль бота (getMe) і стан webhook (getWebhookInfo).",
    )

    p_setup = sub.add_parser(
        "setup",
        help="Зареєструвати webhook (/api/billing/webhooks/telegram) і команди бота.",
    )
    p_setup.add_argument(
        "--url",
        default=None,
        help="Базовий HTTPS URL бекенду (за замовчуванням FRONTEND_APP_URL або Render URL).",
    )
    p_setup.add_argument(
        "--secret",
        default=None,
        help="Секрет для X-Telegram-Bot-Api-Secret-Token (за замовчуванням TELEGRAM_WEBHOOK_SECRET).",
    )
    p_setup.add_argument(
        "--drop-pending",
        action="store_true",
        help="Скинути накопичені pending updates при встановленні webhook.",
    )

    p_del = sub.add_parser(
        "delete-webhook",
        help="Видалити поточний webhook Telegram-бота.",
    )
    p_del.add_argument(
        "--drop-pending",
        action="store_true",
        help="Також скинути накопичені pending updates.",
    )
    return parser


def main(argv: list[str] | None = None) -> int:
    load_dotenv()
    parser = build_parser()
    args = parser.parse_args(argv)

    if args.command == "generate-secret":
        secret = secrets.token_urlsafe(32)
        print(secret)
        print(f"\nДодайте до .env та Render Environment:\nTELEGRAM_WEBHOOK_SECRET={secret}")
        return 0

    if args.command == "status":
        return asyncio.run(_cmd_status())

    if args.command == "setup":
        base_url = str(args.url or _default_base_url())
        secret = str(args.secret or os.getenv("TELEGRAM_WEBHOOK_SECRET") or "").strip()
        return asyncio.run(_cmd_setup(base_url, secret, bool(args.drop_pending)))

    if args.command == "delete-webhook":
        return asyncio.run(_cmd_delete_webhook(bool(args.drop_pending)))

    parser.print_help()
    return 1


if __name__ == "__main__":
    raise SystemExit(main())
