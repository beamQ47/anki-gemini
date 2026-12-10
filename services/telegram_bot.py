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

DEFAULT_BOT_LANG: BotLang = "en"
DEFAULT_APP_URL = "https://anki-ai-workspace.onrender.com"
ALLOWED_UPDATES = ["message", "pre_checkout_query", "callback_query"]

BOT_COMMANDS_UK: list[dict[str, str]] = [
    {"command": "start", "description": "Відкрити Anki AI Workspace і тарифи"},
    {"command": "status", "description": "Перевірити статус Pro-підписки"},
    {"command": "paysupport", "description": "Підтримка щодо оплат і підписки"},
    {"command": "terms", "description": "Умови використання та підписки"},
    {"command": "privacy", "description": "Політика конфіденційності"},
    {"command": "language", "description": "Змінити мову бота (English / Українська)"},
    {"command": "help", "description": "Довідка по командах бота"},
]

BOT_COMMANDS_EN: list[dict[str, str]] = [
    {"command": "start", "description": "Open Anki AI Workspace and plans"},
    {"command": "status", "description": "Check your Pro subscription status"},
    {"command": "paysupport", "description": "Payment and subscription support"},
    {"command": "terms", "description": "Terms of Service and subscription rules"},
    {"command": "privacy", "description": "Privacy Policy and data handling"},
    {"command": "language", "description": "Change bot language (English / Українська)"},
    {"command": "help", "description": "Show bot command reference"},
]

BOT_COMMANDS = BOT_COMMANDS_EN

_user_lang_cache: dict[str, BotLang] = {}
_cached_bot_username: tuple[str, str] | None = None


def clear_runtime_caches() -> None:
    """Очищає кеш мов користувачів і username бота (корисно для тестів)."""
    global _cached_bot_username
    _user_lang_cache.clear()
    _cached_bot_username = None


def normalize_bot_lang(value: Any) -> BotLang | None:
    """Нормалізує код мови бота до 'uk' або 'en' (інакше None)."""
    if not isinstance(value, str):
        return None
    cleaned = value.strip().lower()
    if cleaned == "uk":
        return "uk"
    if cleaned == "en":
        return "en"
    return None


def resolve_bot_lang(saved_lang: Any = None) -> BotLang:
    """Повертає мову бота за збереженим налаштуванням (за замовчуванням 'en')."""
    return normalize_bot_lang(saved_lang) or DEFAULT_BOT_LANG


async def get_user_bot_lang(tg_user_id: str) -> BotLang:
    """Повертає вибрану користувачем мову бота (за замовчуванням 'en')."""
    uid = (tg_user_id or "").strip()
    if not uid:
        return DEFAULT_BOT_LANG
    cached = _user_lang_cache.get(uid)
    if cached is not None:
        return cached
    if database.is_db_configured():
        try:
            raw = await database.get_telegram_user_lang(uid)
            norm = normalize_bot_lang(raw)
            if norm is not None:
                _user_lang_cache[uid] = norm
                return norm
        except Exception as exc:
            logger.warning("telegram_user_lang_load_failed", tg_user_id=uid, error=str(exc))
    return DEFAULT_BOT_LANG


async def set_user_bot_lang(tg_user_id: str, lang: BotLang) -> BotLang:
    """Зберігає вибрану користувачем мову бота в кеш і БД."""
    uid = (tg_user_id or "").strip()
    chosen = normalize_bot_lang(lang) or DEFAULT_BOT_LANG
    if uid:
        _user_lang_cache[uid] = chosen
        if database.is_db_configured():
            try:
                await database.set_telegram_user_lang(uid, chosen)
            except Exception as exc:
                logger.warning("telegram_user_lang_save_failed", tg_user_id=uid, error=str(exc))
    return chosen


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


async def get_bot_url() -> str | None:
    """Повертає пряме посилання https://t.me/<username> на бота (або None)."""
    global _cached_bot_username

    explicit_url = (os.getenv("TELEGRAM_BOT_URL") or "").strip().rstrip("/")
    if explicit_url.startswith(("http://", "https://")):
        return explicit_url

    env_username = (os.getenv("TELEGRAM_BOT_USERNAME") or "").strip().lstrip("@")
    if env_username:
        return f"https://t.me/{env_username}"

    token = _bot_token()
    if not token:
        return None

    if _cached_bot_username is not None and _cached_bot_username[0] == token:
        return f"https://t.me/{_cached_bot_username[1]}"

    try:
        me_resp = await call_telegram_api("getMe", timeout=5.0)
        raw_result = me_resp.get("result")
        result: dict[str, Any] = raw_result if isinstance(raw_result, dict) else {}
        username = str(result.get("username") or "").strip().lstrip("@")
        if username:
            _cached_bot_username = (token, username)
            return f"https://t.me/{username}"
    except Exception as exc:
        logger.warning("telegram_bot_get_me_url_failed", error=str(exc))

    return None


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


async def answer_callback_query(
    callback_query_id: str,
    text: str | None = None,
) -> bool:
    """Підтверджує натискання inline-кнопки в Telegram (best-effort)."""
    if not _bot_token() or not callback_query_id:
        return False

    body: dict[str, Any] = {"callback_query_id": callback_query_id}
    if text:
        body["text"] = text

    try:
        await call_telegram_api("answerCallbackQuery", body)
        return True
    except Exception as exc:
        logger.warning("telegram_bot_answer_callback_failed", error=str(exc))
        return False


async def edit_message_text(
    chat_id: int | str,
    message_id: int,
    text: str,
    *,
    parse_mode: str = "HTML",
    reply_markup: dict[str, Any] | None = None,
    disable_web_page_preview: bool = True,
) -> bool:
    """Редагує існуюче повідомлення бота в Telegram (best-effort)."""
    if not _bot_token():
        return False

    body: dict[str, Any] = {
        "chat_id": chat_id,
        "message_id": message_id,
        "text": text,
        "parse_mode": parse_mode,
        "disable_web_page_preview": disable_web_page_preview,
    }
    if reply_markup is not None:
        body["reply_markup"] = reply_markup

    try:
        await call_telegram_api("editMessageText", body)
        return True
    except Exception as exc:
        logger.warning(
            "telegram_bot_edit_failed",
            chat_id=str(chat_id),
            message_id=message_id,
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


def build_open_app_keyboard(lang: BotLang = DEFAULT_BOT_LANG) -> dict[str, Any]:
    """Формує inline-клавіатуру з кнопкою переходу у веб-застосунок."""
    label = "🚀 Open Anki AI Workspace" if lang == "en" else "🚀 Відкрити Anki AI Workspace"
    return {
        "inline_keyboard": [
            [{"text": label, "url": get_app_url()}],
        ]
    }


def build_language_keyboard(
    current_lang: BotLang = DEFAULT_BOT_LANG,
    *,
    include_open_app: bool = False,
    context: Literal["start", "menu"] = "menu",
) -> dict[str, Any]:
    """Формує inline-клавіатуру вибору мови бота (EN / UK)."""
    prefix = "lang:start:" if context == "start" else "lang:menu:"
    en_btn = {
        "text": "✅ 🇬🇧 English" if current_lang == "en" else "🇬🇧 English",
        "callback_data": f"{prefix}en",
    }
    uk_btn = {
        "text": "✅ 🇺🇦 Українська" if current_lang == "uk" else "🇺🇦 Українська",
        "callback_data": f"{prefix}uk",
    }
    rows: list[list[dict[str, str]]] = []
    if include_open_app:
        open_label = (
            "🚀 Open Anki AI Workspace" if current_lang == "en" else "🚀 Відкрити Anki AI Workspace"
        )
        rows.append([{"text": open_label, "url": get_app_url()}])
    rows.append([en_btn, uk_btn])
    return {"inline_keyboard": rows}


def parse_command(text: str) -> str | None:
    """Виділяє ім'я slash-команди з тексту повідомлення (або None)."""
    stripped = text.strip()
    if not stripped.startswith("/"):
        return None
    first_token = stripped.split(maxsplit=1)[0]
    cmd_part = first_token[1:].split("@", maxsplit=1)[0].strip().lower()
    return cmd_part or None


def _format_date(value: Any, lang: BotLang = DEFAULT_BOT_LANG) -> str:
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


def _render_start_text(lang: BotLang = DEFAULT_BOT_LANG) -> str:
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
            "Choose language below or use /language anytime.\n"
            "Available commands: /status, /paysupport, /terms, /privacy, /language, /help"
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
        "Оберіть мову нижче або скористайтеся /language будь-коли.\n"
        "Доступні команди: /status, /paysupport, /terms, /privacy, /language, /help"
    )


def _render_language_text(lang: BotLang = DEFAULT_BOT_LANG, *, updated: bool = False) -> str:
    if updated:
        if lang == "en":
            return (
                "<b>Bot language</b>\n\n"
                "Language changed to <b>English</b> 🇬🇧.\n"
                "You can change it anytime with /language."
            )
        return (
            "<b>Мова бота</b>\n\n"
            "Мову змінено на <b>українську</b> 🇺🇦.\n"
            "Змінити мову можна будь-коли командою /language."
        )
    if lang == "en":
        return "<b>Bot language</b>\n\nChoose your preferred language for bot messages:"
    return "<b>Мова бота</b>\n\nОберіть бажану мову повідомлень бота:"


def _render_help_text(lang: BotLang = DEFAULT_BOT_LANG) -> str:
    if lang == "en":
        return (
            "<b>Bot commands reference</b>\n\n"
            "• /start — overview, plans, and web app button\n"
            "• /status — check your current Pro subscription status\n"
            "• /paysupport — payment, auto-renewal, and refund support\n"
            "• /terms — Terms of Service and Telegram Stars subscription rules\n"
            "• /privacy — Privacy Policy and data handling\n"
            "• /language — change bot language (English / Українська)\n"
            "• /help — show this help message"
        )
    return (
        "<b>Довідка по командах бота</b>\n\n"
        "• /start — головне меню, тарифи та кнопка входу в застосунок\n"
        "• /status — перевірити поточний статус Pro-підписки\n"
        "• /paysupport — підтримка щодо оплат, автопродовження і повернень\n"
        "• /terms — умови використання та підписки Telegram Stars\n"
        "• /privacy — політика конфіденційності та обробка даних\n"
        "• /language — змінити мову бота (English / Українська)\n"
        "• /help — показати цю довідку"
    )


def _render_paysupport_text(lang: BotLang = DEFAULT_BOT_LANG) -> str:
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


def _render_terms_text(lang: BotLang = DEFAULT_BOT_LANG) -> str:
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


def _render_privacy_text(lang: BotLang = DEFAULT_BOT_LANG) -> str:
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


async def _render_status_text(tg_user_id: str, lang: BotLang = DEFAULT_BOT_LANG) -> str:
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
    lang = await get_user_bot_lang(tg_user_id)
    keyboard = build_open_app_keyboard(lang)

    cmd = parse_command(text)
    if cmd == "start":
        await send_message(
            chat_id,
            _render_start_text(lang),
            reply_markup=build_language_keyboard(lang, include_open_app=True, context="start"),
        )
        return {"ok": True, "type": "command", "command": "start"}

    if cmd in ("language", "lang"):
        await send_message(
            chat_id,
            _render_language_text(lang),
            reply_markup=build_language_keyboard(lang, include_open_app=False, context="menu"),
        )
        return {"ok": True, "type": "command", "command": "language"}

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
            "Use /start, /status, /paysupport, /terms, /privacy, or /language, "
            "or open the web app with the button below."
            if lang == "en"
            else "Скористайтеся командами /start, /status, /paysupport, /terms, /privacy або /language, "
            "або відкрийте веб-застосунок кнопкою нижче."
        )
        await send_message(chat_id, fallback_text, reply_markup=keyboard)
        return {"ok": True, "type": "fallback"}

    return {"ok": True, "ignored": True}


async def handle_callback_query(callback_query: dict[str, Any]) -> dict[str, Any]:
    """Обробляє натискання inline-кнопок (перемикання мови бота)."""
    callback_id = str(callback_query.get("id") or "")
    data = str(callback_query.get("data") or "")
    from_user = callback_query.get("from")
    tg_user_id = str(from_user.get("id") or "") if isinstance(from_user, dict) else ""

    raw_msg = callback_query.get("message")
    msg: dict[str, Any] = raw_msg if isinstance(raw_msg, dict) else {}
    raw_chat = msg.get("chat")
    chat_id = raw_chat.get("id") if isinstance(raw_chat, dict) else None
    message_id = msg.get("message_id")

    if data in ("lang:start:en", "lang:start:uk", "lang:menu:en", "lang:menu:uk"):
        parts = data.split(":")
        context: Literal["start", "menu"] = "start" if parts[1] == "start" else "menu"
        new_lang: BotLang = "uk" if parts[2] == "uk" else "en"

        await set_user_bot_lang(tg_user_id, new_lang)
        toast = (
            "Мову змінено на українську 🇺🇦" if new_lang == "uk" else "Language set to English 🇬🇧"
        )
        if callback_id:
            await answer_callback_query(callback_id, text=toast)

        if context == "start":
            new_text = _render_start_text(new_lang)
            new_markup = build_language_keyboard(new_lang, include_open_app=True, context="start")
        else:
            new_text = _render_language_text(new_lang, updated=True)
            new_markup = build_language_keyboard(new_lang, include_open_app=False, context="menu")

        if chat_id and isinstance(message_id, int):
            edited = await edit_message_text(
                chat_id,
                message_id,
                new_text,
                reply_markup=new_markup,
            )
            if not edited:
                await send_message(chat_id, new_text, reply_markup=new_markup)
        elif chat_id:
            await send_message(chat_id, new_text, reply_markup=new_markup)

        return {
            "ok": True,
            "type": "callback_query",
            "action": "set_language",
            "lang": new_lang,
        }

    if callback_id:
        await answer_callback_query(callback_id)
    return {"ok": True, "ignored": True}


async def notify_payment_success(
    chat_id: int | str,
    period_end: datetime,
    *,
    lang: BotLang = DEFAULT_BOT_LANG,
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
    lang: BotLang = DEFAULT_BOT_LANG,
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
