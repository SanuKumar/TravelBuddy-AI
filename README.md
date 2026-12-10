# TravelBuddy AI

A production-oriented, multi-agent AI travel planning platform built with **LangGraph**, **FastAPI**, **React 19 (Vite)**, **PostgreSQL**, and **Redis**. It turns natural-language trip requests into structured travel plans with live flights, hotel discovery & detail pages, destination photo carousels, visual budget breakdowns, and multi-turn itinerary refinements.

> Open [`demo.excalidraw`](./demo.excalidraw) in [Excalidraw](https://excalidraw.com) (or the VS Code Excalidraw extension) for the full editable system architecture diagram.

## Key Features

### Multi-Agent AI Orchestration (LangGraph)
- **Parallel Fan-Out / Fan-In:** Runs `flight_agent` (AviationStack) and `hotel_agent` (Tavily hotels + destination photos) concurrently to reduce end-to-end latency.
- **Conditional Multi-Turn Routing:** `router_agent` inspects PostgreSQL checkpoint history and routes follow-up requests (`refine_itinerary`, `update_hotels`, `update_flights`, or `full_plan`) without redundant external API calls.
- **Real-Time SSE Streaming:** Streams live node-level progress, routing mode, per-node timings, and Groq token telemetry over `POST /api/travel/stream` with cancellation support.
- **Zero-Extra-Call Structured Budget Extraction:** Validates embedded `budget-json` output with Pydantic to power visual budget charts without adding extra LLM latency.

### Full-Stack Product Experience (React 19 + Vite)
- **Multi-Page SPA Routing:** `/` (Trip Planner), `/trips/:threadId` (Saved Trip deep-links), `/hotels` (Hotel Explorer with live search & price-tier filters), and `/hotels/:hotelId` (Hotel Details with amenities, match score, photo gallery, and one-click trip actions).
- **Rich Visuals & Exports:** Destination & hotel **Photo Carousels** with fullscreen lightbox (via Tavily image search), **SVG Budget Breakdown** donut chart with target budget compliance, collapsible **Day-by-Day Itinerary Cards** with per-day refinement, **PDF export**, and **Calendar (`.ics`) export**.
- **Workspace Polish:** Quick Trip Builder, curated starter trip cards, searchable **Saved Trips** sidebar, Dark/Light theme switcher, toast notifications, and live infrastructure health popover.

### Security, Persistence & DevOps
- **Hybrid User Isolation & Auth:** Zero-friction **HMAC-signed `HttpOnly` guest session cookies** plus optional **Email/Password JWT Accounts** (`scrypt` password hashing, `HttpOnly` cookies, automatic guest-to-account trip migration, profile & password updates via `PATCH /api/auth/me`, and strict `owner_id` IDOR protection on every trip route).
- **Production Resilience:** `psycopg_pool` PostgreSQL connection pooling inside FastAPI `lifespan`, Redis caching with automatic in-memory LRU TTL fallback, retries with backoff, per-IP sliding-window rate limiting, `X-Request-ID` correlation logs, and `/health` + `/health/ready` probes.
- **Automated Quality & Deployment:** Multi-stage `Dockerfile`, one-command `docker-compose.yml`, Render Blueprint (`render.yaml`), `pytest` suite, `ruff` linting, offline/live **AI evaluation harness** (`evals/`), and GitHub Actions CI.

## System Architecture

```mermaid
flowchart TB
    UI["React 19 + Vite SPA<br/>/ Planner • /trips/:id • /hotels • /hotels/:id"]
    API["FastAPI + Uvicorn (app.py, auth.py)<br/>SSE Streaming • Rate Limiter • scrypt + HS256 JWT + Guest Cookies"]
    Router["router_agent<br/>Intent & Multi-Turn Routing"]
    Flight["flight_agent<br/>AviationStack + IATA"]
    Hotel["hotel_agent<br/>Tavily Hotels + Photos"]
    Itin["itinerary_agent<br/>Groq LLM"]
    Final["final_agent<br/>Markdown + Pydantic Budget"]
    PG[("PostgreSQL (psycopg_pool)<br/>checkpoints • travel_trips • travel_users")]
    Redis[("Redis / In-Memory TTL Cache")]

    UI -->|"HTTPS / SSE + HttpOnly Cookies"| API
    API --> Router
    Router -->|"full_plan (parallel)"| Flight
    Router -->|"full_plan (parallel)"| Hotel
    Router -.->|"refine_itinerary"| Itin
    Flight --> Itin
    Hotel --> Itin
    Itin --> Final
    Flight --> Redis
    Hotel --> Redis
    Final --> PG
    API --> PG
```

## Tech Stack

| Area | Technology |
|---|---|
| Backend | Python 3.11, FastAPI, Uvicorn, Pydantic |
| AI Orchestration | LangGraph, LangChain, Groq (`ChatGroq`) |
| Auth & Security | `scrypt` password KDF, HS256 JWT, HMAC-signed `HttpOnly` cookies |
| Database & Cache | PostgreSQL (`psycopg_pool`), Redis (with automatic in-memory TTL fallback) |
| External Data | AviationStack (live flights), Tavily (hotel research + destination photos) |
| Frontend | React 19, React Router v7, Vite, Lucide Icons, `react-markdown`, `html2pdf.js` |
| DevOps & Quality | Multi-stage Docker, Docker Compose, Render (`render.yaml`), GitHub Actions, Pytest, Ruff |

## Project Structure

```text
TravelBuddy-AI/
├── app.py                   # FastAPI server, SSE streaming, auth/trip/hotel APIs & SPA serving
├── auth.py                  # scrypt password hashing, HS256 JWT & signed guest session cookies
├── backend.py               # LangGraph parallel/conditional workflow & PostgreSQL repositories
├── requirements.txt         # Production Python dependencies
├── requirements-dev.txt     # Dev & test dependencies (pytest, httpx, ruff)
├── pyproject.toml           # Pytest and Ruff configuration
├── Dockerfile               # Multi-stage build (Node 22 React build + Python 3.11 runtime)
├── docker-compose.yml       # Local full stack (App + PostgreSQL 16 + Redis 7)
├── render.yaml              # Render Blueprint (Docker Web Service + Postgres + Key Value)
├── .env.example             # Environment variable template
├── demo.excalidraw          # Editable Excalidraw v2 architecture diagram
├── .github/workflows/ci.yml # CI: ruff, pytest, offline AI evals, Vite build & Docker build
├── frontend/                # React 19 + Vite SPA
│   ├── src/
│   │   ├── pages/           # HotelsPage, HotelDetailPage
│   │   ├── components/      # TopNavbar, TripSidebar, PlannerCard, AgentTimeline,
│   │   │                    # ResultSection, BudgetBreakdown, PhotoCarousel,
│   │   │                    # AuthModal, ProfileModal
│   │   └── utils/           # icsExport.js
├── tools/                   # flight_tool.py, tavily_tool.py, cache.py
├── evals/                   # Golden dataset & offline/live AI evaluation harness
└── tests/                   # Automated pytest unit & API tests
```

## Prerequisites

- Python 3.11+
- Node.js 20+ and npm
- PostgreSQL (or Docker Desktop for one-command local Postgres + Redis)
- API keys for **Groq**, **Tavily**, and **AviationStack**

## Quick Start

### 1. Configure Environment Variables

Copy `.env.example` to `.env` and fill in your API keys:

```bash
cp .env.example .env
```

Key variables:
- `DATABASE_URL` — PostgreSQL connection URL (auto-wired inside `docker-compose.yml`)
- `GROQ_API_KEY`, `TAVILY_API_KEY`, `AVIATIONSTACK_API_KEY` — required for live travel results & photos
- `AUTH_SECRET_KEY` — strong random secret for JWT and guest session cookie signing
- `COOKIE_SECURE` — `false` for local HTTP, `true` in HTTPS production (e.g., Render)
- `REDIS_URL` — optional Redis URL (falls back automatically to an in-memory TTL cache if omitted)

### Option A: One-Command Local Stack (Docker Compose — Recommended)

```bash
docker compose up --build
```

Open [http://127.0.0.1:8000](http://127.0.0.1:8000) (includes PostgreSQL 16 + Redis 7 + built React app).

### Option B: Local Development Mode (Hot Reload)

Install dependencies:

```bash
python3.11 -m venv .venv && source .venv/bin/activate
pip install -r requirements.txt -r requirements-dev.txt
cd frontend && npm install && cd ..
```

Run FastAPI and Vite in two terminals:

```bash
# Terminal 1 (Backend on :8000)
python app.py

# Terminal 2 (React Vite dev server on :5173 with /api & /health proxy)
cd frontend && npm run dev
```

Open [http://localhost:5173](http://localhost:5173).

### Option C: Single-Server Production Mode

```bash
cd frontend && npm run build && cd ..
python app.py
```

## Deploying to Render

This repository includes a [`render.yaml`](./render.yaml) Blueprint for Render:

1. Connect the repository on Render (**New → Blueprint**) or deploy a Docker Web Service manually.
2. Add your secret env vars (`GROQ_API_KEY`, `TAVILY_API_KEY`, `AVIATIONSTACK_API_KEY`). `DATABASE_URL`, `REDIS_URL`, `AUTH_SECRET_KEY`, and `COOKIE_SECURE=true` are wired automatically by `render.yaml`.
3. **Redis is optional:** if you skip Render Key Value (`REDIS_URL` unset), TravelBuddy AI runs seamlessly using its thread-safe in-memory LRU TTL cache.

## API Reference

| Method | Endpoint | Description |
|---|---|---|
| `GET` | `/health` | Fast liveness probe |
| `GET` | `/health/ready` | Readiness probe (PostgreSQL pool + Redis/memory cache status) |
| `POST` | `/api/travel/stream` | Stream live LangGraph agent updates + final plan via SSE |
| `POST` | `/api/travel` | Generate/refine a travel plan synchronously (JSON) |
| `GET` | `/api/trips` | List saved trips for the current authenticated user or guest session |
| `GET` | `/api/trips/{thread_id}` | Fetch a saved trip (enforces `owner_id` ownership) |
| `GET` | `/api/trips/{thread_id}/hotels` | Fetch structured hotels for a saved trip |
| `DELETE` | `/api/trips/{thread_id}` | Delete a trip and its LangGraph checkpoints (owner-only) |
| `GET` | `/api/hotels/search?q=...` | Search live hotels & photos via Tavily |
| `GET` | `/api/auth/me` | Return current user or guest session context |
| `PATCH` | `/api/auth/me` | Update authenticated user's name, email, and/or password |
| `POST` | `/api/auth/register` | Register account & migrate guest trips |
| `POST` | `/api/auth/login` | Sign in & migrate guest trips |
| `POST` | `/api/auth/logout` | Clear auth cookie and revert to guest session |

## Running Tests, AI Evals & Linting

```bash
pip install -r requirements.txt -r requirements-dev.txt
ruff check .
pytest -v
python evals/run_evals.py --mode offline --min-score 95
```

To run end-to-end live AI evaluations (requires `.env` keys and PostgreSQL):

```bash
python evals/run_evals.py --mode live --min-score 80 --report evals/last_report.json
```

## Architecture Decisions & Trade-offs

- **Parallel Fan-Out + Conditional Routing (LangGraph):** Flight and hotel lookups execute concurrently on initial plans to cut latency, while follow-ups reuse PostgreSQL-checkpointed data and jump directly to `itinerary_agent` (or only the targeted research node).
- **Hybrid Guest Session + Optional JWT Auth:** HMAC-signed `HttpOnly` guest cookies isolate every visitor's trips immediately without a login wall, while optional accounts (`scrypt` + HS256 JWT) sync trips across devices and automatically claim guest trips on sign-in.
- **Dedicated `travel_trips` Table Alongside LangGraph Checkpoints:** Keeps LangGraph checkpoints focused on graph state resumption while enabling indexed owner-scoped listing, hotel cards, trip photo galleries, and budget summaries.
- **Redis with Automatic In-Memory Fallback:** Uses Redis when `REDIS_URL` is configured (Docker Compose / Render Key Value) and degrades gracefully to a thread-safe in-memory LRU TTL cache in single-instance deployments.
- **Zero-Extra-Call Structured Budget Extraction:** `final_agent` emits a fenced `budget-json` block validated via Pydantic and stripped from the human-readable Markdown before rendering the SVG budget donut chart.
