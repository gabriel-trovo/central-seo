# Central SEO

Self-hosted dashboard that pulls Google Search Console data for many domains into your own database, so the numbers stay queryable after Search Console's 16-month window and across every property at once.

[Leia em português](README.pt-BR.md)

![Overview page showing clicks, impressions, CTR and average position for a demo property](docs/screenshots/overview.webp)

<sub>Screenshots use the synthetic dataset from `backend/scripts/seed_demo.py` (example.com, generated numbers). The app itself never shows placeholder data: without a connection the dashboard says it is disconnected.</sub>

## Why I built it

I run SEO for a group of sites in the same niche. Search Console's interface works one property at a time, and its API returns different totals depending on which dimensions you ask for. I wanted one place that collects every property daily, keeps each dimension cut separate so totals stay honest, and makes clear which days Google has not finalised yet.

## What it does

- **Projects, domains and URLs.** Register by hand or paste a list; URLs are normalised and deduplicated, up to 1,000 per project.
- **Read-only Google connection.** OAuth with the `webmasters.readonly` scope only. Properties are imported and linked to your domains automatically, respecting the difference between domain properties (`sc-domain:`) and URL-prefix properties. A link you remove by hand stays removed on the next import.
- **Daily collection in ten dimension cuts.** Date, page, query, country, device, and the page/query crosses with country and device. Each cut is stored separately because Search Console omits low-volume rows, so summing a detailed cut never matches the property total.
- **Incremental sync.** The first run backfills 28 days. Later runs re-open the last 5 days, since those numbers still change, and catch up on gaps in blocks of at most 31 days. Today is always left out; dates inside the last 3 days are flagged as still open.
- **Polite to the API.** 60 requests per minute, pagination with `rowLimit`/`startRow`, a 100,000-row ceiling per cut, and exponential backoff on 429/500/503 that honours `Retry-After`.
- **Tokens encrypted at rest** with Fernet. The API never returns them, and a revoked grant is detected and shown as such.

![Metrics page grouped by search query](docs/screenshots/metrics-queries.webp)

## Stack

| Layer | Tools |
|---|---|
| API | Python 3.12, FastAPI, Pydantic v2, SQLAlchemy 2, Alembic |
| Collection | httpx, Celery worker and beat, Redis |
| Storage | PostgreSQL in Docker, SQLite for local development |
| Security | PyJWT sessions, PBKDF2 password hashing, Fernet token encryption |
| Frontend | React 19, TypeScript, Vite, Tailwind CSS 4, Recharts |
| Tests | pytest, 16 tests, Google API fully simulated |

## Architecture

```mermaid
flowchart LR
    UI[React dashboard] -->|REST + JWT| API[FastAPI]
    API --> DB[(PostgreSQL / SQLite)]
    API -->|queue sync job| Q[Redis]
    Q --> W[Celery worker]
    B[Celery beat, 06:15 UTC] --> Q
    W -->|rate-limited, paginated| GSC[Search Console API]
    W --> DB
```

The sync pipeline takes the API client as a parameter. Production passes the real Search Console client; tests and the demo seed pass a fake one. That keeps windowing, deduplication and fresh-data rules testable without touching Google.

```
backend/
  app/api/          REST endpoints: auth, projects, integrations, search console
  app/services/     sync pipeline, API client, rate limiter, token manager, matching rules
  app/tasks/        Celery tasks
  alembic/          migrations
  scripts/          demo seed
  tests/            pytest suite
frontend/
  src/pages/        overview, domains, metrics, integrations, settings
```

## Try it without Google credentials

```bash
cd backend
python -m venv .venv && source .venv/bin/activate   # Windows: .venv\Scripts\Activate.ps1
pip install -r requirements.txt
cp .env.example .env
python -m scripts.seed_demo
uvicorn app.main:app --reload --port 8000
```

In another terminal:

```bash
cd frontend
npm install
npm run dev
```

Open http://localhost:5173 and sign in with `demo@example.com` / `demo-password-123`. The seed runs the real sync pipeline against a synthetic client, so the 28 days you see went through the same code path as a live collection.

## Connect a real Search Console account

Create an OAuth client in Google Cloud with the Search Console API enabled, add the redirect URI `http://localhost:8000/api/integrations/google/callback`, and set `GOOGLE_CLIENT_ID` and `GOOGLE_CLIENT_SECRET` in `backend/.env`. The Portuguese README has the click-by-click version.

## Run with Docker

```bash
cp .env.example .env    # fill SECRET_KEY, TOKEN_ENCRYPTION_KEY and the Google credentials
docker compose up --build
```

Compose starts PostgreSQL, Redis, the API, the worker, the scheduler and the dashboard.

## Tests

```bash
cd backend
pytest
```

The suite uses in-memory SQLite and a simulated Google API. It covers the sync window rules, pagination and backoff, property-to-domain matching, idempotent re-sync, and that tokens never leave the API.

## Scope and next steps

This release covers registration and Search Console collection. Rank tracking, technical audits and alerts come after the collection has been validated against real properties over a longer period.

The interface is in Brazilian Portuguese.

## Rights

Published for portfolio review. © Gabriel Trovó. All rights reserved.
