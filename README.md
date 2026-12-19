# Anki AI Workspace

[![CI](https://github.com/beamQ47/anki-gemini/actions/workflows/ci.yml/badge.svg)](https://github.com/beamQ47/anki-gemini/actions/workflows/ci.yml)
![Python 3.13](https://img.shields.io/badge/Python-3.13-3776AB?logo=python&logoColor=white)
![FastAPI](https://img.shields.io/badge/FastAPI-0.141-009688?logo=fastapi&logoColor=white)
![React 19](https://img.shields.io/badge/React-19-61DAFB?logo=react&logoColor=black)
![TypeScript](https://img.shields.io/badge/TypeScript-7.0-3178C6?logo=typescript&logoColor=white)

Full-stack AI-powered workspace for generating, styling, previewing, and exporting Anki flashcard decks (`.apkg`), paired with a companion Telegram bot for launching the app, checking subscription status, and paying with Telegram Stars (`XTR`).

- **Live Web App:** [anki-ai-workspace.onrender.com](https://anki-ai-workspace.onrender.com) *(hosted on Render free tier — cold start takes ~30–60 seconds)*
- **Telegram Bot:** [@AnkiAIWorkspaceBot](https://t.me/AnkiAIWorkspaceBot)
- **Repository:** [github.com/beamQ47/anki-gemini](https://github.com/beamQ47/anki-gemini)

---

## The Problem & Solution

**The Problem:** Turning lectures, notes, PDFs, or transcripts into high-quality Anki cards is tedious and error-prone. Learners spend more time copy-pasting content, debugging HTML/CSS card templates, fixing broken LaTeX formulas, and packaging `.apkg` files than actually studying. Single-provider LLM tools also stall frequently under free-tier `429` / `503` rate limits.

**The Solution:** **Anki AI Workspace** streamlines the entire pipeline inside one web studio and companion Telegram bot:
1. Upload study materials or chat with the AI to generate structured notes and flashcards (with automatic JSON repair and chunked generation).
2. Preview cards live inside an isolated Anki frame (`AnkiCardFrame`) with **KaTeX** math rendering and customizable CSS/HTML shells and background media.
3. Organize cards into hierarchical decks and subdecks with version history/rollback, then export directly to `.apkg`.
4. Stay reliable on free-tier LLMs with automatic multi-provider fallback across **Google Gemini**, **Groq**, and **OpenRouter** free models, complete with per-model cooldown tracking.

---

## Key Features

- **Multi-Provider AI & Smart Fallback** — Dynamic catalog supporting **Google Gemini** (`google-genai`), **Groq** LPU models, and free **OpenRouter** models (`:free` / zero-price). Includes automatic failover, per-model cooldowns on `429`/overload, chunked card generation, and structured JSON repair.
- **Per-Mode AI Workflows** — Dedicated model-chain presets across four modes: `universal`, `style`, `deck`, and `import`.
- **Document Upload & Import Parser** — Attach files directly in chat (up to **8 MB** on Free, **25 MB** on Pro) or import structured card lists.
- **Hierarchical Decks & Live Anki Preview** — Create and reorganize nested decks/subdecks, edit notes, inspect live rendered cards with **KaTeX** math support, manage custom card styles (CSS + HTML shells + background images), roll back deck/style versions, and export valid `.apkg` packages (`genanki` on the backend + `jszip`/`sql.js` on the client).
- **Bilingual UI & Bot (`EN` / `UK`)** — Instant switching between English and Ukrainian across both the React web app and the Telegram bot.
- **Companion Telegram Bot ([@AnkiAIWorkspaceBot](https://t.me/AnkiAIWorkspaceBot))** — Provides `/start`, `/status`, `/paysupport`, `/terms`, `/privacy`, `/language`, and `/help`, plus native **Telegram Stars (`XTR`)** checkout and webhook processing.
- **Subscriptions & Billing** — Free and Pro tiers (`30` / `500` monthly generations) backed by **Telegram Stars (`XTR`)** and **Patreon OAuth2 + Webhooks**.
- **Production Hardening & Observability** — Supabase Auth JWT verification, per-minute/per-day rate limiting, HTTP security headers (`nosniff`, `DENY`, strict referrer/permissions policies), structured JSON logging (`structlog`), and a Prometheus `/metrics` endpoint.

---

## Screenshots

### Web App (Live on Render)

| Dark Theme | Light Theme |
| :---: | :---: |
| ![Anki AI Workspace login screen in dark mode](docs/screenshots/login-dark.png) | ![Anki AI Workspace login screen in light mode](docs/screenshots/login-light.png) |

*Captured from [anki-ai-workspace.onrender.com](https://anki-ai-workspace.onrender.com) at `1280×800` in English.*

### Companion Bot & Authenticated Workspace

| Telegram Bot | Authenticated Workspace |
| :---: | :---: |
| <img src="assets/telegram-bot-avatar.png" alt="Anki AI Workspace Telegram bot avatar" width="120" /> | *Screenshot pending (auth-gated)* |
| [@AnkiAIWorkspaceBot](https://t.me/AnkiAIWorkspaceBot) | Chat studio, deck tree, live card preview & style editor |

> **TODO:** Add real screenshots of the Telegram bot chat (`docs/screenshots/telegram-bot.png`) and the authenticated workspace (`docs/screenshots/workspace.png`) when available.

---

## Architecture & Tech Stack

```mermaid
flowchart LR
    U[User] --> WEB["React 19 + Vite SPA\n(Tailwind CSS 4, KaTeX)"]
    U --> TG["Telegram Bot\n(@AnkiAIWorkspaceBot)"]
    WEB -->|REST + JWT| API["FastAPI Backend\n(Python 3.13, Uvicorn)"]
    TG -->|Webhook / Stars XTR| API
    PAT[Patreon OAuth2 / Webhooks] --> API
    API --> AUTH[Supabase Auth]
    API --> DB["PostgreSQL\n(Supabase Pooler :6543)"]
    API --> AI["AI Providers\n(Gemini / Groq / OpenRouter)"]
    API --> APKG[".apkg Export\n(genanki)"]
```

| Layer | Technologies |
| :--- | :--- |
| **Backend** | Python 3.13, FastAPI, Uvicorn, Pydantic, `asyncpg`, `genanki`, `httpx`, `structlog`, `prometheus-client` |
| **Frontend** | React 19, TypeScript, Vite 8, Tailwind CSS 4, KaTeX, DOMPurify, Marked, Motion, Lucide React, JSZip, `sql.js` |
| **Database & Auth** | PostgreSQL (Supabase Transaction Pooler on port `6543`), Alembic & SQL migrations (`db/migrations/`), Supabase Auth |
| **AI Providers** | Google Gemini (`google-genai`), Groq, OpenRouter (free models auto-discovered & cached) |
| **Payments & Bot** | Telegram Bot API (Telegram Stars `XTR`), Patreon OAuth2 & Webhooks |
| **Deployment & CI** | Render (`render.yaml`, Frankfurt region), GitHub Actions (`.github/workflows/ci.yml`) |

---

## Quick Start (Local Development)

### Prerequisites

- **Python 3.13+**
- **Node.js 22+**
- **PostgreSQL** (local instance or Supabase project)
- At least one AI API key: `GEMINI_API_KEY`, `GROQ_API_KEY`, or `OPENROUTER_API_KEY`

### 1. Clone & Install Backend Dependencies

```bash
git clone https://github.com/beamQ47/anki-gemini.git
cd anki-gemini

python -m venv venv
# Windows (PowerShell):
.\venv\Scripts\Activate.ps1
# macOS / Linux:
# source venv/bin/activate

pip install -r requirements.txt
```

### 2. Configure Environment

Copy `.env.example` to `.env` and fill in the required values:

```bash
cp .env.example .env
```

Key variable groups (see [`.env.example`](.env.example) for the full list and notes):

| Group | Variables | Notes |
| :--- | :--- | :--- |
| **Database** | `DATABASE_URL` *(or `DB_HOST`, `DB_PORT`, `DB_NAME`, `DB_USER`, `DB_PASSWORD`)* | Use port `6543` for Supabase Transaction Pooler on IPv4-only hosts like Render free tier. |
| **AI Providers** | `GEMINI_API_KEY`, `GROQ_API_KEY`, `OPENROUTER_API_KEY` | At least one key is required. Optional overrides: `GEMINI_MODEL_CHAIN`, `GEMINI_THINKING_BUDGET`, `MODEL_CATALOG_TTL_SEC`, `MODEL_COOLDOWN_SEC`. |
| **Supabase Auth** | `SUPABASE_URL`, `SUPABASE_ANON_KEY` | Required for user authentication and JWT verification. |
| **Uploads & Limits** | `MAX_UPLOAD_BYTES`, `CHAT_RATE_LIMIT_PER_MIN`, `CHAT_RATE_LIMIT_PER_DAY`, `METRICS_TOKEN` | Optional quota and Prometheus endpoint configuration. |
| **Billing & Bot** | `BILLING_SIGNING_SECRET`, `FRONTEND_APP_URL`, `TELEGRAM_BOT_TOKEN`, `TELEGRAM_BOT_USERNAME`, `TELEGRAM_WEBHOOK_SECRET`, `TELEGRAM_PRO_STARS_AMOUNT`, `TELEGRAM_SUPPORT_CONTACT`, `PATREON_*` | Optional for local dev; required to enable Telegram Stars / Patreon Pro subscriptions. |

### 3. Run Database Migrations

```bash
alembic upgrade head
```

*(Incremental SQL migrations for Supabase deployments live in `db/migrations/` and can be applied via `python db/migrate.py`.)*

### 4. Build the Frontend

```bash
cd frontend
npm ci
npm run build
cd ..
```

### 5. Start the Server

FastAPI serves both the REST API and the built React SPA from `frontend/dist`:

```bash
uvicorn main:app --host 0.0.0.0 --port 8000 --reload
```

Open `http://localhost:8000` in your browser. Health check is available at `GET /api/health`.

### Optional: Configure the Telegram Bot Webhook

```bash
python scripts/setup_telegram_bot.py generate-secret
python scripts/setup_telegram_bot.py setup
python scripts/setup_telegram_bot.py status
```

Requires `TELEGRAM_BOT_TOKEN`, `TELEGRAM_WEBHOOK_SECRET`, and an `https://` `FRONTEND_APP_URL`.

---

## Testing & CI

Every push and pull request to `main` runs the following checks in [`.github/workflows/ci.yml`](.github/workflows/ci.yml):

```bash
# Lint & format (Ruff)
ruff check .
ruff format --check .

# Strict type checking (mypy)
mypy --strict api services anki_ids.py auth.py db.py observability.py alembic/env.py

# Python tests (requires Postgres for DB tests)
python test/test_ids.py
python test/test_db.py
python test/test_auth.py
python test/test_canonical_models.py
python test/test_export_subtree.py
python test/test_regressions.py
# Or run the full suite locally:
pytest

# JavaScript tests (Node)
node test/model.test.js
node test/decktree.test.js
node test/deckui.test.js

# Frontend build (Vite)
cd frontend && npm run build
```

When all jobs pass on `main`, the workflow triggers an automatic deploy to Render.
