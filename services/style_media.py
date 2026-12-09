"""Генерація та пакування фонових зображень стилів для превʼю й експорту .apkg."""

import asyncio
import hashlib
import os
import re
import uuid
from typing import Any

from google import genai

STYLE_MEDIA_DIR = os.path.abspath(
    os.path.join(os.path.dirname(__file__), "..", "data", "style_media")
)

DEFAULT_IMAGE_MODELS = [
    "gemini-3.1-flash-image-preview",
    "gemini-2.5-flash-image",
    "gemini-3.1-flash-lite-image",
]

IMAGE_MODEL_CHAIN: list[str] = [
    m.strip()
    for m in os.getenv("GEMINI_IMAGE_MODEL_CHAIN", ",".join(DEFAULT_IMAGE_MODELS)).split(",")
    if m.strip()
] or list(DEFAULT_IMAGE_MODELS)

_STYLE_MEDIA_URL_RE = re.compile(
    r"""(?:https?://[^/\s)'"]+)?/api/style-media/([a-zA-Z0-9_.-]+)""",
    re.IGNORECASE,
)

_EXT_BY_MIME = {
    "image/png": ".png",
    "image/webp": ".webp",
    "image/jpeg": ".jpg",
    "image/jpg": ".jpg",
}

_EXT_BY_SUFFIX = {
    ".png": ".png",
    ".webp": ".webp",
    ".jpg": ".jpg",
    ".jpeg": ".jpg",
}

MAX_STYLE_BG_BYTES = 5 * 1024 * 1024

_STYLE_BG_BLOCK_RE = re.compile(
    r"\n*/\*\s*STYLE_BG_START\s*\*/[\s\S]*?/\*\s*STYLE_BG_END\s*\*/\n*",
    re.IGNORECASE,
)
_OWNER_TAG_RE = re.compile(r"^style-bg-u([0-9a-f]{10})-", re.IGNORECASE)


def _user_owner_tag(user_id: str) -> str:
    return hashlib.sha256(user_id.encode("utf-8")).hexdigest()[:10]


def detect_image_extension(data: bytes) -> str | None:
    """Визначає формат зображення (PNG/JPG/WEBP) за magic bytes, ігноруючи MIME/розширення."""
    if not data:
        return None
    if data.startswith(b"\x89PNG\r\n\x1a\n"):
        return ".png"
    if data.startswith(b"\xff\xd8\xff"):
        return ".jpg"
    if len(data) >= 12 and data[:4] == b"RIFF" and data[8:12] == b"WEBP":
        return ".webp"
    return None


def save_uploaded_style_background(
    data: bytes,
    content_type: str | None = None,
    filename: str | None = None,
    user_id: str | None = None,
) -> tuple[str, str]:
    """Зберігає завантажений користувачем фон (PNG/JPG/WEBP, до 5 МБ) у `data/style_media`."""
    if not data:
        raise ValueError("Файл фону порожній")
    if len(data) > MAX_STYLE_BG_BYTES:
        raise ValueError("Розмір фону перевищує 5 МБ")

    ext = detect_image_extension(data)
    if not ext:
        raise ValueError("Підтримуються лише валідні зображення PNG, JPG або WEBP")

    if user_id:
        out_name = f"style-bg-u{_user_owner_tag(user_id)}-{uuid.uuid4().hex[:16]}{ext}"
    else:
        out_name = f"style-bg-{uuid.uuid4().hex[:16]}{ext}"
    ensure_style_media_dir()
    out_path = os.path.join(STYLE_MEDIA_DIR, out_name)
    with open(out_path, "wb") as fh:
        fh.write(data)
    return out_name, f"/api/style-media/{out_name}"


def remove_style_background_css(css: str) -> str:
    """Видаляє блок користувацького фону (`STYLE_BG_START..END`) та посилання `/api/style-media/...` з CSS."""
    cleaned = _STYLE_BG_BLOCK_RE.sub("\n", css or "")
    cleaned = re.sub(
        r"""background-image\s*:\s*[^;]*?/api/style-media/[^;]*;\s*""",
        "",
        cleaned,
        flags=re.IGNORECASE,
    )
    cleaned = re.sub(
        r"""url\(\s*['"]?(?:https?://[^/\s)'"]+)?/api/style-media/[a-zA-Z0-9_.-]+['"]?\s*\)\s*,?\s*""",
        "",
        cleaned,
        flags=re.IGNORECASE,
    )
    return cleaned.strip()


def apply_style_background_css(css: str, media_url: str) -> str:
    """Акуратно додає або оновлює шар фонового зображення у CSS стилю."""
    base = remove_style_background_css(css)
    block = (
        "/* STYLE_BG_START */\n"
        "body, .card {\n"
        f'  background-image: linear-gradient(rgba(16, 14, 24, 0.56), rgba(16, 14, 24, 0.72)), url("{media_url}");\n'
        "  background-size: cover;\n"
        "  background-position: center;\n"
        "  background-repeat: no-repeat;\n"
        "}\n"
        "/* STYLE_BG_END */"
    )
    return f"{base}\n\n{block}" if base else block


def ensure_style_media_dir() -> str:
    os.makedirs(STYLE_MEDIA_DIR, exist_ok=True)
    return STYLE_MEDIA_DIR


def resolve_style_media_path(filename: str, user_id: str | None = None) -> str | None:
    """Повертає безпечний абсолютний шлях до файлу медіа стилю, перевіряючи власника."""
    clean = os.path.basename((filename or "").strip())
    if not clean or clean != filename or ".." in clean:
        return None
    if user_id:
        owner_match = _OWNER_TAG_RE.match(clean)
        if owner_match and owner_match.group(1).lower() != _user_owner_tag(user_id):
            return None
    full = os.path.abspath(os.path.join(STYLE_MEDIA_DIR, clean))
    base = os.path.abspath(STYLE_MEDIA_DIR)
    try:
        if os.path.commonpath([base, full]) != base:
            return None
    except ValueError:
        return None
    return full if os.path.isfile(full) else None


def delete_style_media_file(filename: str, user_id: str | None = None) -> bool:
    """Видаляє медіафайл стилю, якщо він належить користувачу та існує."""
    path = resolve_style_media_path(filename, user_id=user_id)
    if not path:
        return False
    try:
        os.remove(path)
        return True
    except OSError:
        return False


def extract_style_media_filenames(
    css: str = "",
    templates: list[dict[str, Any]] | None = None,
    user_id: str | None = None,
) -> list[str]:
    """Збирає унікальні імена файлів із `/api/style-media/<name>`, які фізично існують на диску."""
    chunks = [css or ""]
    for tpl in templates or []:
        if isinstance(tpl, dict):
            chunks.append(str(tpl.get("qfmt") or ""))
            chunks.append(str(tpl.get("afmt") or ""))

    found: list[str] = []
    seen: set[str] = set()
    for chunk in chunks:
        for match in _STYLE_MEDIA_URL_RE.finditer(chunk):
            fname = match.group(1)
            if fname in seen:
                continue
            if resolve_style_media_path(fname, user_id=user_id):
                seen.add(fname)
                found.append(fname)
    return found


def collect_style_media_paths(
    css: str = "",
    templates: list[dict[str, Any]] | None = None,
    user_id: str | None = None,
) -> list[str]:
    """Повертає список абсолютних шляхів до медіафайлів стилю для `genanki.Package.media_files`."""
    paths: list[str] = []
    for fname in extract_style_media_filenames(css, templates, user_id=user_id):
        p = resolve_style_media_path(fname, user_id=user_id)
        if p:
            paths.append(p)
    return paths


def rewrite_style_media_urls_for_apkg(text: str) -> str:
    """Переписує `/api/style-media/<file>` на `<file>` для сумісності з Anki Desktop/Mobile."""
    if not text or "/api/style-media/" not in text:
        return text
    return _STYLE_MEDIA_URL_RE.sub(lambda m: m.group(1), text)


def _extract_image_bytes(response: Any) -> tuple[bytes, str] | None:
    """Витягує (image_bytes, mime_type) з відповіді Gemini image-моделі."""
    candidates = getattr(response, "candidates", None) or []
    for cand in candidates:
        content = getattr(cand, "content", None)
        parts = getattr(content, "parts", None) or []
        for part in parts:
            inline = getattr(part, "inline_data", None)
            if inline is None:
                continue
            data = getattr(inline, "data", None)
            mime = str(getattr(inline, "mime_type", "") or "image/png").split(";")[0].strip().lower()
            if isinstance(data, (bytes, bytearray)) and len(data) > 0:
                return bytes(data), mime
    return None


def _log_monitor_event(text: str, level: str = "warning", model: str | None = None) -> None:
    """Безпечно записує подію в ProcessMonitor, не ламаючи автономні виклики."""
    try:
        from services.process_monitor import get_monitor

        get_monitor().log_event(text, level=level, model=model)
    except Exception:
        pass


async def generate_style_background_image(
    image_prompt: str,
    client: Any = None,
    timeout_sec: float = 35.0,
) -> tuple[str, str] | None:
    """Генерує фонове зображення через Gemini Image API і зберігає у `data/style_media`.

    Повертає `(filename, public_url)` або `None`, якщо генерація недоступна.
    """
    prompt = (image_prompt or "").strip()
    if not prompt:
        return None

    if client is None:
        from services import gemini as gemini_svc
        client = gemini_svc.client
    if client is None:
        _log_monitor_event(
            "Генерацію фонового зображення пропущено: GEMINI_API_KEY / клієнт не ініціалізовано.",
            level="error",
        )
        return None

    aio_models = getattr(getattr(client, "aio", None), "models", None)
    gen_fn = getattr(aio_models, "generate_content", None)
    if gen_fn is None:
        _log_monitor_event(
            "Генерацію фонового зображення пропущено: клієнт Gemini не підтримує aio.models.generate_content.",
            level="error",
        )
        return None

    safe_prompt = (
        f"{prompt}. Clean aesthetic background illustration for study flashcards, "
        "no text, no letters, no watermarks, balanced composition, full bleed."
    )

    last_error = ""
    for model in IMAGE_MODEL_CHAIN:
        try:
            config = genai.types.GenerateContentConfig(response_modalities=["IMAGE"])
            response = await asyncio.wait_for(
                gen_fn(model=model, contents=safe_prompt, config=config),
                timeout=timeout_sec,
            )
            extracted = _extract_image_bytes(response)
            if not extracted:
                last_error = "модель не повернула зображення"
                _log_monitor_event(
                    f"Image API ({model}): {last_error}",
                    level="warning",
                    model=model,
                )
                continue
            img_bytes, mime = extracted
            ext = _EXT_BY_MIME.get(mime, ".png")
            filename = f"style-bg-{uuid.uuid4().hex[:12]}{ext}"
            ensure_style_media_dir()
            out_path = os.path.join(STYLE_MEDIA_DIR, filename)
            with open(out_path, "wb") as fh:
                fh.write(img_bytes)
            _log_monitor_event(
                f"Згенеровано фонове зображення стилю ({filename})",
                level="info",
                model=model,
            )
            return filename, f"/api/style-media/{filename}"
        except Exception as exc:
            err_msg = str(exc).strip() or type(exc).__name__
            if len(err_msg) > 180:
                err_msg = err_msg[:180] + "…"
            last_error = f"{type(exc).__name__}: {err_msg}"
            _log_monitor_event(
                f"Помилка Image API ({model}): {last_error}",
                level="warning",
                model=model,
            )
            continue

    _log_monitor_event(
        f"Не вдалося згенерувати фонове зображення стилю жодною моделлю ({last_error or 'невідома помилка'}).",
        level="error",
    )
    return None
