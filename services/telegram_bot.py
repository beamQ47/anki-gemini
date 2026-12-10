"""Telegram-бот для Anki AI Workspace: команди підтримки Stars, статус Pro та сповіщення."""

from __future__ import annotations

import html
import os
from datetime import UTC, datetime
from typing import Any, Literal

import httpx
import structlog

import db as database
from services.plans import get_plan_limits

logger = structlog.get_logger(__name__)

BotLang = Literal["uk", "en"]

DEFAULT_APP_URL = "https://anki-ai-workspace.onrender.com"
ALLOWED_UPDATES = ["message", "pre_checkout_query"]

BOT_COMMANDS_UK: list[dict[str, str]] = [
    {"command": "start", "description": "Відкрити Anki AI Workspace і тарифи"},
    {"command": "status", "description": "Перевірити статус Pro-підписки"},
    {"command": "paysupport", "description": "Підтримка щодо оплат і підписки"},
    {"command": "terms", "description": "Умови використання та підписки"},
    {"command": "privacy", "description": "Політика конфіденційності"},
    {"command": "help", "description": "Довідка по командах бота"},
]

BOT_COMMANDS_EN: list[dict[str, str]] = [
    {"command": "start", "description": "Open Anki AI Workspace and plans"},
    {"command": "status", "description": "Check your Pro subscription status"},
    {"command": "paysupport", "description": "Payment and subscription support"},
    {"command": "terms", "description": "Terms of Service and subscription rules"},
    {"command": "privacy", "description": "Privacy Policy and data handling"},
    {"command": "help", "description": "Show bot command reference"},
]

BOT_COMMANDS = BOT_COMMANDS_UK


def resolve_bot_lang(language_code: Any) -> BotLang:
    """Визначає мову відповіді бота ('uk' або 'en') за Telegram language_code."""
    if isinstance(language_code, str) and language_code.strip():
        return "uk" if language_code.strip().lower().startswith("uk") else "en"
    return "uk"


def _bot_token() -> str:
    return (os.getenv("TELEGRAM_BOT_TOKEN") or "").strip()


def get_app_url() -> str:
    """Повертає валідний публічний URL веб-застосунку для кнопок бота."""
    raw = (os.getenv("FRONTEND_APP_URL") or "").strip().rstrip("/")
    if raw.startswith(("http://", "https://")):
        return raw
    return DEFAULT_APP_URL


def get_support_contact() -> str:
    """Повертає контакт підтримки з TELEGRAM_SUPPORT_CONTACT (або порожній рядок)."""
    return (os.getenv("TELEGRAM_SUPPORT_CONTACT") or "").strip()


async def call_telegram_api(
    method: str,
    payload: dict[str, Any] | None = None,
    *,
    timeout: float = 15.0,
) -> dict[str, Any]:
    """Викликає метод Telegram Bot API та повертає JSON-відповідь."""
    token = _bot_token()
    if not token:
        raise ValueError("TELEGRAM_BOT_TOKEN не налаштовано")

    url = f"https://api.telegram.org/bot{token}/{method}"
    async with httpx.AsyncClient(timeout=timeout) as client:
        resp = await client.post(url, json=payload or {})
        try:
            raw: Any = resp.json()
        except ValueError:
            raw = {}
        data: dict[str, Any] = raw if isinstance(raw, dict) else {}
        if resp.is_error or not data.get("ok"):
            desc = (
                data.get("description") or resp.reason_phrase or "Невідома помилка Telegram Bot API"
            )
            raise ValueError(f"Telegram {method} failed ({resp.status_code}): {desc}")
        return data


async def send_message(
    chat_id: int | str,
    text: str,
    *,
    parse_mode: str = "HTML",
    reply_markup: dict[str, Any] | None = None,
    disable_web_page_preview: bool = True,
) -> bool:
    """Надсилає повідомлення користувачу в Telegram (best-effort, не кидає винятків)."""
    if not _bot_token():
        logger.warning("telegram_bot_send_skipped", reason="missing_token", chat_id=str(chat_id))
        return False

    body: dict[str, Any] = {
        "chat_id": chat_id,
        "text": text,
        "parse_mode": parse_mode,
        "disable_web_page_preview": disable_web_page_preview,
    }
    if reply_markup is not None:
        body["reply_markup"] = reply_markup

    try:
        await call_telegram_api("sendMessage", body)
        return True
    except Exception as exc:
        logger.warning(
            "telegram_bot_send_failed",
            chat_id=str(chat_id),
            error=str(exc),
        )
        return False


async def set_webhook(
    webhook_url: str,
    secret_token: str,
    *,
    drop_pending_updates: bool = False,
) -> dict[str, Any]:
    """Реєструє HTTPS webhook для Telegram-бота."""
    return await call_telegram_api(
        "setWebhook",
        {
            "url": webhook_url,
            "secret_token": secret_token,
            "allowed_updates": ALLOWED_UPDATES,
            "drop_pending_updates": drop_pending_updates,
        },
    )


async def delete_webhook(*, drop_pending_updates: bool = False) -> dict[str, Any]:
    """Видаляє поточний webhook Telegram-бота."""
    return await call_telegram_api(
        "deleteWebhook",
        {"drop_pending_updates": drop_pending_updates},
    )


async def get_webhook_info() -> dict[str, Any]:
    """Повертає інформацію про поточний webhook Telegram-бота."""
    return await call_telegram_api("getWebhookInfo")


async def set_my_commands() -> dict[str, Any]:
    """Оновлює меню команд бота в Telegram (EN за замовчуванням та UK для uk)."""
    await call_telegram_api("setMyCommands", {"commands": BOT_COMMANDS_EN})
    return await call_telegram_api(
        "setMyCommands",
        {"commands": BOT_COMMANDS_UK, "language_code": "uk"},
    )


async def get_me() -> dict[str, Any]:
    """Повертає профіль поточного Telegram-бота."""
    return await call_telegram_api("getMe")


def build_open_app_keyboard(lang: BotLang = "uk") -> dict[str, Any]:
    """Формує inline-клавіатуру з кнопкою переходу у веб-застосунок."""
    label = "🚀 Open Anki AI Workspace" if lang == "en" else "🚀 Відкрити Anki AI Workspace"
    return {
        "inline_keyboard": [
            [{"text": label, "url": get_app_url()}],
        ]
    }


def parse_command(text: str) -> str | None:
    """Виділяє ім'я slash-команди з тексту повідомлення (або None)."""
    stripped = text.strip()
    if not stripped.startswith("/"):
        return None
    first_token = stripped.split(maxsplit=1)[0]
    cmd_part = first_token[1:].split("@", maxsplit=1)[0].strip().lower()
    return cmd_part or None


def _format_date(value: Any, lang: BotLang = "uk") -> str:
    fmt = "%b %d, %Y" if lang == "en" else "%d.%m.%Y"
    if isinstance(value, datetime):
        dt = value.astimezone(UTC) if value.tzinfo else value.replace(tzinfo=UTC)
        return dt.strftime(fmt)
    if isinstance(value, str) and value.strip():
        try:
            dt = datetime.fromisoformat(value.strip().replace("Z", "+00:00"))
            dt_utc = dt.astimezone(UTC) if dt.tzinfo else dt.replace(tzinfo=UTC)
            return dt_utc.strftime(fmt)
        except ValueError:
            return html.escape(value.strip())
    return "—"


def _render_start_text(lang: BotLang = "uk") -> str:
    free = get_plan_limits("free")
    pro = get_plan_limits("pro")
    if lang == "en":
        return (
            "<b>Welcome to Anki AI Workspace!</b> 🃏\n\n"
            "This bot helps you subscribe to and manage "
            "<b>Anki AI Workspace Pro</b> using <b>Telegram Stars</b>.\n\n"
            "<b>Plans overview:</b>\n"
            f"• <b>Free</b> — {free.monthly_generations} generations/mo, files up to {free.max_upload_mb} MB\n"
            f"• <b>Pro</b> — {pro.monthly_generations} generations/mo, files up to {pro.max_upload_mb} MB "
            f"({pro.stars_monthly} ⭐ / 30 days)\n\n"
            "<b>How to upgrade to Pro:</b>\n"
            "1. Open the web app using the button below and sign in.\n"
            "2. Go to <b>Settings → Billing</b> and choose <b>Telegram Stars</b>.\n"
            "3. After payment, Pro activates instantly and your Telegram account links automatically.\n\n"
            "Available commands: /status, /paysupport, /terms, /privacy, /help"
        )
    return (
        "<b>Вітаємо в Anki AI Workspace!</b> 🃏\n\n"
        "Цей бот допомагає оформлювати та контролювати підписку "
        "<b>Anki AI Workspace Pro</b> за <b>Telegram Stars</b>.\n\n"
        "<b>Порівняння тарифів:</b>\n"
        f"• <b>Free</b> — {free.monthly_generations} генерацій/міс, файли до {free.max_upload_mb} МБ\n"
        f"• <b>Pro</b> — {pro.monthly_generations} генерацій/міс, файли до {pro.max_upload_mb} МБ "
        f"({pro.stars_monthly} ⭐ / 30 днів)\n\n"
        "<b>Як оформити Pro:</b>\n"
        "1. Відкрийте веб-застосунок кнопкою нижче та увійдіть в акаунт.\n"
        "2. Перейдіть у <b>Профіль → Підписка</b> і виберіть оплату через <b>Telegram Stars</b>.\n"
        "3. Після оплати Pro активується миттєво, а ваш Telegram прив'яжеться автоматично.\n\n"
        "Доступні команди: /status, /paysupport, /terms, /privacy, /help"
    )


def _render_help_text(lang: BotLang = "uk") -> str:
    if lang == "en":
        return (
            "<b>Bot commands reference</b>\n\n"
            "• /start — overview, plans, and web app button\n"
            "• /status — check your current Pro subscription status\n"
            "• /paysupport — payment, auto-renewal, and refund support\n"
            "• /terms — Terms of Service and Telegram Stars subscription rules\n"
            "• /privacy — Privacy Policy and data handling\n"
            "• /help — show this help message"
        )
    return (
        "<b>Довідка по командах бота</b>\n\n"
        "• /start — головне меню, тарифи та кнопка входу в застосунок\n"
        "• /status — перевірити поточний статус Pro-підписки\n"
        "• /paysupport — підтримка щодо оплат, автопродовження і повернень\n"
        "• /terms — умови використання та підписки Telegram Stars\n"
        "• /privacy — політика конфіденційності та обробка даних\n"
        "• /help — показати цю довідку"
    )


def _render_paysupport_text(lang: BotLang = "uk") -> str:
    contact = get_support_contact()
    app_url = html.escape(get_app_url())
    if lang == "en":
        contact_line = (
            f"• Support contact: <b>{html.escape(contact)}</b>\n"
            if contact
            else f"• Web app: {app_url}\n"
        )
        return (
            "<b>Payment Support (Telegram Stars)</b>\n\n"
            "<b>Managing auto-renewal:</b>\n"
            "You can cancel auto-renewal anytime in the web app "
            "(<b>Settings → Billing → Cancel subscription</b>) or in your Telegram subscription settings. "
            "Your Pro access remains active until the end of the paid period.\n\n"
            "<b>If you have a payment issue or need a refund:</b>\n"
            "Please have your Anki AI Workspace account email and Telegram Stars transaction ID ready.\n"
            f"{contact_line}"
            "\nView subscription terms: /terms"
        )
    contact_line = (
        f"• Контакт підтримки: <b>{html.escape(contact)}</b>\n"
        if contact
        else f"• Веб-застосунок: {app_url}\n"
    )
    return (
        "<b>Підтримка щодо оплат (Telegram Stars)</b>\n\n"
        "<b>Керування автопродовженням:</b>\n"
        "Вимкнути автопродовження можна будь-коли у веб-застосунку "
        "(<b>Профіль → Підписка → Скасувати підписку</b>) або в налаштуваннях підписок Telegram. "
        "Доступ до Pro зберігається до кінця оплаченого періоду.\n\n"
        "<b>Якщо виникла проблема з оплатою або потрібне повернення:</b>\n"
        "Підготуйте email вашого акаунта в Anki AI Workspace та ID транзакції Telegram Stars.\n"
        f"{contact_line}"
        "\nПереглянути умови підписки: /terms"
    )


def _render_terms_text(lang: BotLang = "uk") -> str:
    pro = get_plan_limits("pro")
    app_url = html.escape(get_app_url())
    if lang == "en":
        return (
            "<b>Terms of Service &amp; Pro Subscription</b>\n\n"
            f"• <b>Price:</b> {pro.stars_monthly} Telegram Stars per 30 days.\n"
            "• <b>Auto-renewal:</b> the subscription renews automatically every 30 days "
            "until canceled.\n"
            f"• <b>Pro benefits:</b> {pro.monthly_generations} AI generations per billing cycle "
            f"and file uploads up to {pro.max_upload_mb} MB.\n"
            "• <b>Activation:</b> instant upon payment confirmation in Telegram.\n"
            "• <b>Cancellation:</b> turning off auto-renewal stops future charges while keeping "
            "Pro active until the end of the current paid period.\n"
            "• <b>Refunds &amp; disputes:</b> see /paysupport.\n\n"
            f"Full Terms of Service: {app_url}/terms\n"
            f"Privacy Policy: {app_url}/privacy"
        )
    return (
        "<b>Умови використання та підписки Pro</b>\n\n"
        f"• <b>Вартість:</b> {pro.stars_monthly} Telegram Stars за кожні 30 днів.\n"
        "• <b>Автопродовження:</b> підписка подовжується автоматично щомісяця (кожні 30 днів) "
        "до моменту скасування.\n"
        f"• <b>Можливості Pro:</b> {pro.monthly_generations} AI-генерацій на білінговий цикл "
        f"та завантаження файлів до {pro.max_upload_mb} МБ.\n"
        "• <b>Активація:</b> миттєво після підтвердження платежу в Telegram.\n"
        "• <b>Скасування:</b> при вимкненні автопродовження наступне списання не відбудеться, "
        "а Pro діятиме до завершення оплаченого періоду.\n"
        "• <b>Повернення та спірні питання:</b> див. /paysupport.\n\n"
        f"Повні умови використання: {app_url}/terms\n"
        f"Політика конфіденційності: {app_url}/privacy"
    )


def _render_privacy_text(lang: BotLang = "uk") -> str:
    app_url = html.escape(get_app_url())
    contact = get_support_contact()
    if lang == "en":
        contact_line = (
            f"• <b>Data deletion requests / support:</b> {html.escape(contact)} (or /paysupport)\n"
            if contact
            else "• <b>Data deletion requests / support:</b> use the /paysupport command\n"
        )
        return (
            "<b>Anki AI Workspace Privacy Policy</b>\n\n"
            "• <b>Account data:</b> email, display name, and user ID are stored in Supabase Auth.\n"
            "• <b>User content:</b> decks, cards, styles, and uploaded materials (PDF/images) "
            "are used solely to generate and store your flashcards.\n"
            "• <b>AI providers:</b> prompts and files are processed by selected models "
            "(Google Gemini, Groq, OpenRouter) and are never sold to third parties.\n"
            "• <b>Stars payments:</b> the bot only stores your Telegram user ID, transaction ID, "
            "and subscription status — with no access to payment cards.\n"
            f"{contact_line}\n"
            f"Full Privacy Policy: {app_url}/privacy"
        )
    contact_line = (
        f"• <b>Запит на видалення даних / підтримка:</b> {html.escape(contact)} (або /paysupport)\n"
        if contact
        else "• <b>Запит на видалення даних / підтримка:</b> скористайтеся командою /paysupport\n"
    )
    return (
        "<b>Політика конфіденційності Anki AI Workspace</b>\n\n"
        "• <b>Дані акаунта:</b> email, відображуване ім'я та ID користувача зберігаються у Supabase Auth.\n"
        "• <b>Контент користувача:</b> колоди, картки, стилі та завантажені матеріали (PDF/зображення) "
        "використовуються для генерації та збереження карток.\n"
        "• <b>AI-провайдери:</b> запити та файли передаються для обробки вибраним моделям "
        "(Google Gemini, Groq, OpenRouter) без продажу ваших даних третім сторонам.\n"
        "• <b>Оплата Stars:</b> бот зберігає лише Telegram user ID, ID транзакції та статус підписки "
        "без доступу до платіжних карток.\n"
        f"{contact_line}\n"
        f"Повна версія політики: {app_url}/privacy"
    )


async def _render_status_text(tg_user_id: str, lang: BotLang = "uk") -> str:
    if not tg_user_id or not database.is_db_configured():
        if lang == "en":
            return (
                "<b>Subscription Status</b>\n\n"
                "Could not check your linked account right now.\n"
                "Open the web app below to view your plan under <b>Settings → Billing</b>."
            )
        return (
            "<b>Статус підписки</b>\n\n"
            "Зараз не вдалося перевірити прив'язаний акаунт.\n"
            "Відкрийте веб-застосунок кнопкою нижче, щоб переглянути тариф у розділі "
            "<b>Профіль → Підписка</b>."
        )

    user_id = await database.find_user_id_by_provider_link("telegram_stars", tg_user_id)
    if not user_id:
        if lang == "en":
            return (
                "<b>Subscription Status</b>\n\n"
                "Your Telegram account is not linked to Anki AI Workspace yet.\n"
                "Open the web app and subscribe to Pro via <b>Telegram Stars</b> — "
                "your account will link automatically after your first payment."
            )
        return (
            "<b>Статус підписки</b>\n\n"
            "Ваш Telegram ще не прив'язаний до акаунта Anki AI Workspace.\n"
            "Відкрийте веб-застосунок та оформіть оплату Pro через <b>Telegram Stars</b> — "
            "після першого платежу прив'язка виконається автоматично."
        )

    from services.billing import get_effective_subscription

    sub = await get_effective_subscription(user_id)
    plan = str(sub.get("plan") or "free")
    status = str(sub.get("status") or "active")
    cancel_at_end = bool(sub.get("cancelAtPeriodEnd"))
    period_end_str = _format_date(sub.get("currentPeriodEnd"), lang=lang)

    if plan == "pro":
        if lang == "en":
            renewal_note = (
                "Auto-renewal is <b>disabled</b> (access remains until the end of the period)."
                if cancel_at_end
                else "Auto-renewal is <b>active</b>."
            )
            return (
                "<b>Subscription Status: Pro ✅</b>\n\n"
                f"• Status: <code>{html.escape(status)}</code>\n"
                f"• Valid until: <b>{period_end_str}</b>\n"
                f"• {renewal_note}"
            )
        renewal_note = (
            "Автопродовження <b>вимкнено</b> (доступ діє до завершення періоду)."
            if cancel_at_end
            else "Автопродовження <b>активне</b>."
        )
        return (
            "<b>Статус підписки: Pro ✅</b>\n\n"
            f"• Стан: <code>{html.escape(status)}</code>\n"
            f"• Діє до: <b>{period_end_str}</b>\n"
            f"• {renewal_note}"
        )

    if lang == "en":
        return (
            "<b>Subscription Status: Free</b>\n\n"
            f"• Status: <code>{html.escape(status)}</code>\n"
            "You do not have an active Pro subscription. You can upgrade anytime in the web app."
        )
    return (
        "<b>Статус підписки: Free</b>\n\n"
        f"• Стан: <code>{html.escape(status)}</code>\n"
        "Активної Pro-підписки зараз немає. Ви можете поновити Pro у веб-застосунку."
    )


async def handle_bot_message(message: dict[str, Any]) -> dict[str, Any]:
    """Обробляє текстові повідомлення та команди Telegram-бота."""
    chat = message.get("chat")
    if not isinstance(chat, dict):
        return {"ok": True, "ignored": True}

    chat_id = chat.get("id")
    chat_type = str(chat.get("type") or "private")
    raw_text = message.get("text")
    text = raw_text.strip() if isinstance(raw_text, str) else ""

    if not chat_id or not text:
        return {"ok": True, "ignored": True}

    from_user = message.get("from")
    tg_user_id = str(from_user.get("id") or "") if isinstance(from_user, dict) else ""
    lang = resolve_bot_lang(from_user.get("language_code") if isinstance(from_user, dict) else None)
    keyboard = build_open_app_keyboard(lang)

    cmd = parse_command(text)
    if cmd == "start":
        await send_message(chat_id, _render_start_text(lang), reply_markup=keyboard)
        return {"ok": True, "type": "command", "command": "start"}

    if cmd == "help":
        await send_message(chat_id, _render_help_text(lang), reply_markup=keyboard)
        return {"ok": True, "type": "command", "command": "help"}

    if cmd == "paysupport":
        await send_message(chat_id, _render_paysupport_text(lang))
        return {"ok": True, "type": "command", "command": "paysupport"}

    if cmd == "terms":
        await send_message(chat_id, _render_terms_text(lang))
        return {"ok": True, "type": "command", "command": "terms"}

    if cmd == "privacy":
        await send_message(chat_id, _render_privacy_text(lang), reply_markup=keyboard)
        return {"ok": True, "type": "command", "command": "privacy"}

    if cmd == "status":
        status_text = await _render_status_text(tg_user_id, lang=lang)
        await send_message(chat_id, status_text, reply_markup=keyboard)
        return {"ok": True, "type": "command", "command": "status"}

    if chat_type == "private":
        fallback_text = (
            "Use /start, /status, /paysupport, /terms, or /privacy, "
            "or open the web app with the button below."
            if lang == "en"
            else "Скористайтеся командами /start, /status, /paysupport, /terms або /privacy, "
            "або відкрийте веб-застосунок кнопкою нижче."
        )
        await send_message(chat_id, fallback_text, reply_markup=keyboard)
        return {"ok": True, "type": "fallback"}

    return {"ok": True, "ignored": True}


async def notify_payment_success(
    chat_id: int | str,
    period_end: datetime,
    *,
    lang: BotLang = "uk",
) -> bool:
    """Надсилає користувачу підтвердження активації Pro після оплати Stars."""
    period_str = _format_date(period_end, lang=lang)
    if lang == "en":
        text = (
            "<b>Payment successful! Pro activated ✅</b>\n\n"
            f"Your <b>Anki AI Workspace Pro</b> subscription is active until <b>{period_str}</b>.\n"
            "Return to the web app to enjoy your upgraded limits."
        )
    else:
        text = (
            "<b>Оплата успішна! Pro активовано ✅</b>\n\n"
            f"Підписка <b>Anki AI Workspace Pro</b> активна до <b>{period_str}</b>.\n"
            "Повертайтеся в застосунок, щоб користуватися збільшеними лімітами."
        )
    return await send_message(
        chat_id,
        text,
        reply_markup=build_open_app_keyboard(lang),
    )


async def notify_payment_refunded(
    chat_id: int | str,
    *,
    lang: BotLang = "uk",
) -> bool:
    """Сповіщає користувача про повернення Stars та переведення тарифу на Free."""
    if lang == "en":
        text = (
            "<b>Payment refunded</b>\n\n"
            "Your Telegram Stars payment has been refunded and your account was switched to <b>Free</b>.\n"
            "If you have any questions, use /paysupport."
        )
    else:
        text = (
            "<b>Платіж повернено</b>\n\n"
            "Оплату Telegram Stars повернено, а тариф акаунта переведено на <b>Free</b>.\n"
            "Якщо маєте запитання, скористайтеся командою /paysupport."
        )
    return await send_message(chat_id, text)
