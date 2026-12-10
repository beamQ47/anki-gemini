"""Anki AI Workspace API — FastAPI application entry point."""

import os
from contextlib import asynccontextmanager

from dotenv import load_dotenv
from fastapi import FastAPI, HTTPException, Request, Response
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles
from starlette.middleware.base import BaseHTTPMiddleware, RequestResponseEndpoint

import db as database
from api.routes import billing, chat, decks, health, notes, styles
from auth import close_http_client
from observability import (
    LoggingMiddleware,
    MetricsMiddleware,
    RequestIDMiddleware,
    metrics_response,
    setup_logging,
)
from services.gemini import MODEL_CHAIN
from services.process_monitor import ProcessMonitor, set_monitor

load_dotenv()

# Configure structured logging first
setup_logging()


@asynccontextmanager
async def lifespan(_: FastAPI):
    # Ініціалізуємо монітор процесів
    monitor = ProcessMonitor(MODEL_CHAIN)
    set_monitor(monitor)
    yield
    await database.close_pool()
    await close_http_client()


class SecurityHeadersMiddleware(BaseHTTPMiddleware):
    """Додає базові HTTP-заголовки безпеки до кожної відповіді."""

    async def dispatch(self, request: Request, call_next: RequestResponseEndpoint) -> Response:
        response = await call_next(request)
        response.headers.setdefault("X-Content-Type-Options", "nosniff")
        response.headers.setdefault("X-Frame-Options", "DENY")
        response.headers.setdefault("Referrer-Policy", "strict-origin-when-cross-origin")
        response.headers.setdefault(
            "Permissions-Policy",
            "camera=(), microphone=(), geolocation=()",
        )
        return response


app = FastAPI(lifespan=lifespan)

# Observability & security middleware
app.add_middleware(SecurityHeadersMiddleware)
app.add_middleware(RequestIDMiddleware)
app.add_middleware(LoggingMiddleware)
app.add_middleware(MetricsMiddleware)

CORS_ORIGINS_RAW = os.getenv(
    "CORS_ORIGINS",
    "http://localhost:8000,http://127.0.0.1:8000,http://localhost:3000,http://127.0.0.1:3000,https://beamq47.github.io,https://anki-ai-workspace.onrender.com",
)
CORS_ORIGINS = [o.strip() for o in CORS_ORIGINS_RAW.split(",") if o.strip()]

app.add_middleware(
    CORSMiddleware,
    allow_origins=CORS_ORIGINS,
    allow_origin_regex=r"^https?://(localhost|127\.0\.0\.1)(:\d+)?$",
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

# Підключаємо маршрути
app.include_router(health.router)
app.include_router(billing.router)
app.include_router(chat.router)
app.include_router(decks.router)
app.include_router(styles.router)
app.include_router(notes.router)

# Prometheus metrics endpoint
app.add_route("/metrics", metrics_response, methods=["GET"])

# Фронтенд віддається самим сервером (React SPA з frontend/dist, з fallback на legacy)
BASE_DIR = os.path.dirname(os.path.abspath(__file__))
FRONTEND_DIST_DIR = os.path.join(BASE_DIR, "frontend", "dist")
FRONTEND_ASSETS_DIR = os.path.join(FRONTEND_DIST_DIR, "assets")

if os.path.isdir(FRONTEND_ASSETS_DIR):
    app.mount("/assets", StaticFiles(directory=FRONTEND_ASSETS_DIR), name="assets")
if os.path.isdir(os.path.join(BASE_DIR, "css")):
    app.mount("/css", StaticFiles(directory=os.path.join(BASE_DIR, "css")), name="css")
if os.path.isdir(os.path.join(BASE_DIR, "js")):
    app.mount("/js", StaticFiles(directory=os.path.join(BASE_DIR, "js")), name="js")


@app.get("/favicon.svg", include_in_schema=False)
def favicon_svg() -> FileResponse:
    svg_path = os.path.join(FRONTEND_DIST_DIR, "favicon.svg")
    if not os.path.isfile(svg_path):
        svg_path = os.path.join(BASE_DIR, "frontend", "public", "favicon.svg")
    if not os.path.isfile(svg_path):
        raise HTTPException(status_code=404, detail="Favicon не знайдено")
    return FileResponse(svg_path, media_type="image/svg+xml")


@app.get("/favicon.ico", include_in_schema=False)
def favicon_ico() -> FileResponse:
    return favicon_svg()


@app.get("/apple-touch-icon.png", include_in_schema=False)
def apple_touch_icon() -> FileResponse:
    icon_path = os.path.join(FRONTEND_DIST_DIR, "apple-touch-icon.png")
    if not os.path.isfile(icon_path):
        icon_path = os.path.join(BASE_DIR, "frontend", "public", "apple-touch-icon.png")
    if not os.path.isfile(icon_path):
        raise HTTPException(status_code=404, detail="Apple touch icon не знайдено")
    return FileResponse(icon_path, media_type="image/png")


@app.get("/")
@app.get("/privacy")
@app.get("/terms")
def index() -> FileResponse:
    dist_index = os.path.join(FRONTEND_DIST_DIR, "index.html")
    if os.path.isfile(dist_index):
        return FileResponse(dist_index, media_type="text/html")
    return FileResponse(os.path.join(BASE_DIR, "index.html"), media_type="text/html")


@app.get("/robots.txt", include_in_schema=False)
def robots_txt() -> FileResponse:
    path = os.path.join(FRONTEND_DIST_DIR, "robots.txt")
    if not os.path.isfile(path):
        raise HTTPException(status_code=404, detail="robots.txt не знайдено")
    return FileResponse(path, media_type="text/plain")


if __name__ == "__main__":
    import uvicorn

    uvicorn.run("main:app", host="127.0.0.1", port=8000, reload=True)
