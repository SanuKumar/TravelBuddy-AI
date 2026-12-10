import asyncio
from collections import defaultdict, deque
from contextlib import asynccontextmanager
import json
import logging
import os
from pathlib import Path
import re
import threading
import time
import traceback
import uuid

from fastapi import FastAPI, HTTPException, Request
from fastapi.concurrency import run_in_threadpool
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse, HTMLResponse, JSONResponse, StreamingResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field
import uvicorn

from auth import (
    AUTH_COOKIE_NAME,
    COOKIE_SECURE,
    GUEST_COOKIE_NAME,
    GUEST_COOKIE_TTL_SECONDS,
    JWT_TTL_SECONDS,
    OwnerContext,
    create_access_token,
    hash_password,
    resolve_owner_from_cookies,
    verify_password,
)
from backend import (
    check_db_health,
    close_travel_graph,
    create_user,
    delete_trip,
    get_trip,
    get_user_by_email,
    get_user_by_id,
    init_travel_graph,
    is_thread_owned_by_other,
    list_trips,
    migrate_guest_trips,
    run_travel_agent,
    stream_travel_agent,
    update_user_profile,
)
from tools.cache import get_cache
from tools.tavily_tool import tavily_search_hotels

LOG_LEVEL = os.getenv("LOG_LEVEL", "INFO").upper()
logging.basicConfig(
    level=getattr(logging, LOG_LEVEL, logging.INFO),
    format="%(asctime)s %(levelname)s [%(name)s] %(message)s",
)
logger = logging.getLogger("travelbuddy.api")

BASE_DIR = Path(__file__).resolve().parent
FRONTEND_DIST_DIR = BASE_DIR / "frontend" / "dist"
FRONTEND_ASSETS_DIR = FRONTEND_DIST_DIR / "assets"


class SlidingWindowRateLimiter:
    """Thread-safe per-client sliding-window rate limiter."""

    def __init__(self, max_requests: int = 20, window_seconds: int = 60):
        self.max_requests = max_requests
        self.window_seconds = window_seconds
        self._hits: dict[str, deque[float]] = defaultdict(deque)
        self._lock = threading.Lock()

    def allow(self, client_key: str) -> tuple[bool, int]:
        if self.max_requests <= 0:
            return True, 0

        now = time.monotonic()
        cutoff = now - self.window_seconds
        with self._lock:
            bucket = self._hits[client_key]
            while bucket and bucket[0] <= cutoff:
                bucket.popleft()

            if len(bucket) >= self.max_requests:
                retry_after = max(1, int(bucket[0] + self.window_seconds - now) + 1)
                return False, retry_after

            bucket.append(now)
            return True, 0

    def reset(self) -> None:
        with self._lock:
            self._hits.clear()


rate_limiter = SlidingWindowRateLimiter(
    max_requests=int(os.getenv("RATE_LIMIT_PER_MINUTE", "20")),
    window_seconds=60,
)


@asynccontextmanager
async def lifespan(_app: FastAPI):
    try:
        await run_in_threadpool(init_travel_graph)
    except Exception as exc:
        logger.warning(
            "Deferred LangGraph/PostgreSQL initialization (will retry on request): %s",
            exc,
        )
    yield
    await run_in_threadpool(close_travel_graph)


app = FastAPI(
    title="TravelBuddy AI",
    description="LangGraph Multi-Agent Travel Planner with React & FastAPI",
    version="2.1.0",
    lifespan=lifespan,
)

cors_origins_env = os.getenv(
    "CORS_ORIGINS",
    "http://localhost:5173,http://127.0.0.1:5173,http://localhost:8000,http://127.0.0.1:8000",
)
cors_origins = [
    origin.strip() for origin in cors_origins_env.split(",") if origin.strip()
]

app.add_middleware(
    CORSMiddleware,
    allow_origins=cors_origins,
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)


@app.middleware("http")
async def request_context_middleware(request: Request, call_next):
    request_id = request.headers.get("X-Request-ID") or uuid.uuid4().hex
    request.state.request_id = request_id
    owner = resolve_owner_from_cookies(request.cookies)
    request.state.owner = owner
    start = time.perf_counter()

    response = await call_next(request)

    if owner.new_guest_cookie and not owner.is_authenticated:
        response.set_cookie(
            key=GUEST_COOKIE_NAME,
            value=owner.new_guest_cookie,
            max_age=GUEST_COOKIE_TTL_SECONDS,
            httponly=True,
            samesite="lax",
            secure=COOKIE_SECURE,
            path="/",
        )

    duration_ms = round((time.perf_counter() - start) * 1000, 2)
    response.headers["X-Request-ID"] = request_id
    logger.info(
        "request_id=%s owner=%s method=%s path=%s status=%d duration_ms=%.2f",
        request_id,
        owner.owner_id,
        request.method,
        request.url.path,
        response.status_code,
        duration_ms,
    )
    return response


if FRONTEND_ASSETS_DIR.is_dir():
    app.mount(
        "/assets",
        StaticFiles(directory=str(FRONTEND_ASSETS_DIR)),
        name="assets",
    )


class TravelRequest(BaseModel):
    message: str = Field(..., max_length=4000)
    thread_id: str | None = Field(default=None, max_length=128)


class RegisterRequest(BaseModel):
    name: str = Field(..., min_length=2, max_length=80)
    email: str = Field(..., min_length=5, max_length=254)
    password: str = Field(..., min_length=8, max_length=128)


class LoginRequest(BaseModel):
    email: str = Field(..., min_length=5, max_length=254)
    password: str = Field(..., min_length=1, max_length=128)


class UpdateProfileRequest(BaseModel):
    name: str | None = Field(default=None, min_length=2, max_length=80)
    email: str | None = Field(default=None, min_length=5, max_length=254)
    current_password: str | None = Field(default=None, max_length=128)
    new_password: str | None = Field(default=None, min_length=8, max_length=128)


_EMAIL_RE = re.compile(r"^[^@\s]+@[^@\s]+\.[^@\s]+$")


def _get_owner(request: Request) -> OwnerContext:
    owner = getattr(request.state, "owner", None)
    if owner is None:
        owner = resolve_owner_from_cookies(request.cookies)
        request.state.owner = owner
    return owner


def _set_auth_cookie(response: JSONResponse, token: str) -> None:
    response.set_cookie(
        key=AUTH_COOKIE_NAME,
        value=token,
        max_age=JWT_TTL_SECONDS,
        httponly=True,
        samesite="lax",
        secure=COOKIE_SECURE,
        path="/",
    )


@app.get("/api/auth/me")
async def auth_me(request: Request):
    owner = _get_owner(request)
    return {
        "authenticated": owner.is_authenticated,
        "owner_id": owner.owner_id,
        "user": owner.user,
    }


@app.patch("/api/auth/me")
async def auth_update_profile(request: Request, payload: UpdateProfileRequest):
    owner = _get_owner(request)
    if not owner.is_authenticated or not owner.user:
        return JSONResponse(
            status_code=401,
            content={"success": False, "error": "Please sign in to update your profile."},
        )

    user_id = owner.user["id"]
    clean_name = " ".join(payload.name.strip().split()) if payload.name is not None else None
    clean_email = payload.email.strip().lower() if payload.email is not None else None

    if clean_name is not None and len(clean_name) < 2:
        return JSONResponse(
            status_code=400,
            content={"success": False, "error": "Name must be at least 2 characters."},
        )

    if clean_email is not None:
        if not _EMAIL_RE.match(clean_email):
            return JSONResponse(
                status_code=400,
                content={"success": False, "error": "Please enter a valid email address."},
            )
        existing = await run_in_threadpool(get_user_by_email, clean_email)
        if existing and existing["id"] != user_id:
            return JSONResponse(
                status_code=409,
                content={
                    "success": False,
                    "error": "Another account is already using this email address.",
                },
            )

    new_password_hash = None
    if payload.new_password:
        if not payload.current_password:
            return JSONResponse(
                status_code=400,
                content={
                    "success": False,
                    "error": "Current password is required to set a new password.",
                },
            )
        db_user = await run_in_threadpool(
            get_user_by_id, user_id, include_password=True
        )
        if not db_user or not await run_in_threadpool(
            verify_password, payload.current_password, db_user["password_hash"]
        ):
            return JSONResponse(
                status_code=401,
                content={"success": False, "error": "Current password is incorrect."},
            )
        new_password_hash = await run_in_threadpool(hash_password, payload.new_password)

    try:
        updated_user = await run_in_threadpool(
            update_user_profile,
            user_id,
            name=clean_name,
            email=clean_email,
            password_hash=new_password_hash,
        )
    except Exception as exc:
        logger.error("Profile update failed for %s: %s", user_id, exc)
        return JSONResponse(
            status_code=500,
            content={"success": False, "error": "Could not update user profile."},
        )

    if not updated_user:
        return JSONResponse(
            status_code=404,
            content={"success": False, "error": "User account not found."},
        )

    refreshed_token = create_access_token(
        updated_user["id"], updated_user["email"], updated_user["name"]
    )
    response = JSONResponse(
        content={
            "success": True,
            "user": updated_user,
        }
    )
    _set_auth_cookie(response, refreshed_token)
    return response


@app.post("/api/auth/register")
async def auth_register(request: Request, payload: RegisterRequest):
    email = payload.email.strip().lower()
    if not _EMAIL_RE.match(email):
        return JSONResponse(
            status_code=400,
            content={"success": False, "error": "Please enter a valid email address."},
        )

    existing = await run_in_threadpool(get_user_by_email, email)
    if existing:
        return JSONResponse(
            status_code=409,
            content={
                "success": False,
                "error": "An account with this email already exists.",
            },
        )

    pw_hash = await run_in_threadpool(hash_password, payload.password)
    try:
        user = await run_in_threadpool(create_user, payload.name, email, pw_hash)
    except Exception as exc:
        logger.error("User registration failed: %s", exc)
        return JSONResponse(
            status_code=500,
            content={"success": False, "error": "Could not create account."},
        )

    owner = _get_owner(request)
    migrated = await run_in_threadpool(migrate_guest_trips, owner.guest_id, user["id"])
    token = create_access_token(user["id"], user["email"], user["name"])

    response = JSONResponse(
        status_code=201,
        content={
            "success": True,
            "user": user,
            "migrated_trips": migrated,
        },
    )
    _set_auth_cookie(response, token)
    return response


@app.post("/api/auth/login")
async def auth_login(request: Request, payload: LoginRequest):
    email = payload.email.strip().lower()
    user_record = await run_in_threadpool(get_user_by_email, email)

    if not user_record or not await run_in_threadpool(
        verify_password, payload.password, user_record["password_hash"]
    ):
        return JSONResponse(
            status_code=401,
            content={"success": False, "error": "Invalid email or password."},
        )

    public_user = {
        "id": user_record["id"],
        "email": user_record["email"],
        "name": user_record["name"],
        "created_at": user_record.get("created_at"),
    }

    owner = _get_owner(request)
    migrated = await run_in_threadpool(
        migrate_guest_trips, owner.guest_id, public_user["id"]
    )
    token = create_access_token(
        public_user["id"], public_user["email"], public_user["name"]
    )

    response = JSONResponse(
        content={
            "success": True,
            "user": public_user,
            "migrated_trips": migrated,
        }
    )
    _set_auth_cookie(response, token)
    return response


@app.post("/api/auth/logout")
async def auth_logout():
    response = JSONResponse(content={"success": True})
    response.delete_cookie(key=AUTH_COOKIE_NAME, path="/")
    return response


def _client_identifier(request: Request) -> str:
    forwarded = request.headers.get("X-Forwarded-For")
    if forwarded:
        return forwarded.split(",")[0].strip()
    return request.client.host if request.client else "unknown"


@app.post("/api/travel")
async def travel_planner(request: Request, request_data: TravelRequest):
    allowed, retry_after = rate_limiter.allow(_client_identifier(request))
    if not allowed:
        return JSONResponse(
            status_code=429,
            headers={"Retry-After": str(retry_after)},
            content={
                "success": False,
                "error": f"Rate limit exceeded. Please retry in {retry_after} seconds.",
            },
        )

    owner = _get_owner(request)
    if request_data.thread_id and await run_in_threadpool(
        is_thread_owned_by_other, request_data.thread_id, owner.owner_id
    ):
        return JSONResponse(
            status_code=403,
            content={
                "success": False,
                "error": "You do not have access to this trip thread.",
            },
        )

    try:
        user_message = request_data.message.strip()

        if not user_message:
            return JSONResponse(
                status_code=400,
                content={
                    "success": False,
                    "error": "Message cannot be empty",
                },
            )

        result = await run_in_threadpool(
            run_travel_agent,
            user_input=user_message,
            thread_id=request_data.thread_id,
            owner_id=owner.owner_id,
        )

        return JSONResponse(
            content={
                "success": True,
                "thread_id": result["thread_id"],
                "intent": result.get("intent", "full_plan"),
                "answer": result["answer"],
                "flight_results": result["flight_results"],
                "hotel_results": result["hotel_results"],
                "hotel_items": result.get("hotel_items", []),
                "trip_photos": result.get("trip_photos", []),
                "itinerary": result["itinerary"],
                "budget_breakdown": result.get("budget_breakdown"),
                "llm_calls": result["llm_calls"],
                "node_timings": result.get("node_timings", {}),
                "token_usage": result.get("token_usage", {}),
                "total_duration_s": result.get("total_duration_s"),
            }
        )

    except Exception as e:
        logger.error(
            "request_id=%s travel_planner_error=%s",
            getattr(request.state, "request_id", "-"),
            e,
        )
        traceback.print_exc()

        return JSONResponse(
            status_code=500,
            content={
                "success": False,
                "error": str(e),
            },
        )


@app.post("/api/travel/stream")
async def travel_planner_stream(request: Request, request_data: TravelRequest):
    allowed, retry_after = rate_limiter.allow(_client_identifier(request))
    if not allowed:
        return JSONResponse(
            status_code=429,
            headers={"Retry-After": str(retry_after)},
            content={
                "success": False,
                "error": f"Rate limit exceeded. Please retry in {retry_after} seconds.",
            },
        )

    owner = _get_owner(request)
    if request_data.thread_id and await run_in_threadpool(
        is_thread_owned_by_other, request_data.thread_id, owner.owner_id
    ):
        return JSONResponse(
            status_code=403,
            content={
                "success": False,
                "error": "You do not have access to this trip thread.",
            },
        )

    user_message = request_data.message.strip()
    if not user_message:
        return JSONResponse(
            status_code=400,
            content={
                "success": False,
                "error": "Message cannot be empty",
            },
        )

    request_id = getattr(request.state, "request_id", "-")
    loop = asyncio.get_running_loop()
    queue: asyncio.Queue[dict | None] = asyncio.Queue()
    stop_event = threading.Event()

    def producer() -> None:
        try:
            for event in stream_travel_agent(
                user_input=user_message,
                thread_id=request_data.thread_id,
                owner_id=owner.owner_id,
            ):
                if stop_event.is_set():
                    break
                loop.call_soon_threadsafe(queue.put_nowait, event)
        except Exception as exc:
            logger.error(
                "request_id=%s travel_stream_error=%s",
                request_id,
                exc,
            )
            traceback.print_exc()
            loop.call_soon_threadsafe(
                queue.put_nowait,
                {"type": "error", "error": str(exc)},
            )
        finally:
            loop.call_soon_threadsafe(queue.put_nowait, None)

    worker = threading.Thread(target=producer, daemon=True)
    worker.start()

    async def event_generator():
        try:
            while True:
                item = await queue.get()
                if item is None:
                    break
                if await request.is_disconnected():
                    stop_event.set()
                    break
                yield f"data: {json.dumps(item)}\n\n"
        finally:
            stop_event.set()

    return StreamingResponse(
        event_generator(),
        media_type="text/event-stream",
        headers={
            "Cache-Control": "no-cache",
            "Connection": "keep-alive",
            "X-Accel-Buffering": "no",
        },
    )


@app.get("/api/hotels/search")
async def search_hotels_endpoint(
    request: Request,
    q: str = "",
    limit: int = 8,
):
    allowed, retry_after = rate_limiter.allow(_client_identifier(request))
    if not allowed:
        return JSONResponse(
            status_code=429,
            headers={"Retry-After": str(retry_after)},
            content={
                "success": False,
                "hotels": [],
                "error": f"Rate limit exceeded. Please retry in {retry_after} seconds.",
            },
        )

    cleaned = q.strip()
    if not cleaned:
        return JSONResponse(
            status_code=400,
            content={"success": False, "hotels": [], "error": "Search query 'q' is required."},
        )

    safe_limit = max(1, min(int(limit), 12))
    search_query = (
        cleaned
        if "hotel" in cleaned.lower()
        else f"Best hotels in {cleaned}"
    )

    result = await run_in_threadpool(
        tavily_search_hotels,
        query=search_query,
        max_results=safe_limit,
    )
    if result.get("error") and not result.get("hotels"):
        return JSONResponse(
            status_code=503,
            content={
                "success": False,
                "hotels": [],
                "error": result["error"],
            },
        )

    return {
        "success": True,
        "query": cleaned,
        "hotels": result.get("hotels", []),
    }


@app.get("/api/trips/{thread_id}/hotels")
async def get_trip_hotels(request: Request, thread_id: str):
    owner = _get_owner(request)
    try:
        trip = await run_in_threadpool(get_trip, thread_id, owner.owner_id)
    except Exception as exc:
        logger.warning("Failed to load hotels for trip %s: %s", thread_id, exc)
        return JSONResponse(
            status_code=503,
            content={"success": False, "hotels": [], "error": str(exc)},
        )

    if not trip:
        raise HTTPException(status_code=404, detail="Trip not found")

    return {
        "success": True,
        "thread_id": thread_id,
        "trip_title": trip.get("title", ""),
        "hotels": trip.get("hotel_items") or [],
    }


@app.get("/api/trips")
async def get_saved_trips(request: Request, limit: int = 30):
    owner = _get_owner(request)
    try:
        trips = await run_in_threadpool(list_trips, owner.owner_id, limit=limit)
        return {"success": True, "trips": trips, "owner_id": owner.owner_id}
    except Exception as exc:
        logger.warning("Failed to list saved trips: %s", exc)
        return JSONResponse(
            status_code=503,
            content={"success": False, "trips": [], "error": str(exc)},
        )


@app.get("/api/trips/{thread_id}")
async def get_saved_trip(request: Request, thread_id: str):
    owner = _get_owner(request)
    try:
        trip = await run_in_threadpool(get_trip, thread_id, owner.owner_id)
    except Exception as exc:
        logger.warning("Failed to load trip %s: %s", thread_id, exc)
        return JSONResponse(
            status_code=503,
            content={"success": False, "error": str(exc)},
        )

    if not trip:
        raise HTTPException(status_code=404, detail="Trip not found")

    return {"success": True, "trip": trip}


@app.delete("/api/trips/{thread_id}")
async def remove_saved_trip(request: Request, thread_id: str):
    owner = _get_owner(request)
    try:
        deleted = await run_in_threadpool(delete_trip, thread_id, owner.owner_id)
    except Exception as exc:
        logger.warning("Failed to delete trip %s: %s", thread_id, exc)
        return JSONResponse(
            status_code=503,
            content={"success": False, "error": str(exc)},
        )

    if not deleted:
        raise HTTPException(status_code=404, detail="Trip not found")

    return {"success": True, "thread_id": thread_id}


@app.get("/health")
async def health_check():
    """Fast liveness probe."""
    return {
        "status": "ok",
        "message": "AI Travel Planner API is running",
    }


@app.get("/health/ready")
async def readiness_check():
    """Readiness probe verifying PostgreSQL connectivity and cache status."""
    db_ok, db_detail = await run_in_threadpool(check_db_health)
    cache = get_cache()
    cache_ok = cache.is_healthy()

    payload = {
        "status": "ready" if db_ok else "degraded",
        "dependencies": {
            "postgres": {"ok": db_ok, "detail": db_detail},
            "cache": {"ok": cache_ok, "backend": cache.backend_name},
        },
    }
    return JSONResponse(status_code=200 if db_ok else 503, content=payload)


def _serve_frontend_index():
    index_file = FRONTEND_DIST_DIR / "index.html"
    if index_file.is_file():
        return FileResponse(index_file)

    return HTMLResponse(
        status_code=503,
        content=(
            "<h1>Frontend build not found</h1>"
            "<p>Run <code>cd frontend &amp;&amp; npm install &amp;&amp; npm run build</code> "
            "or start the Vite dev server with <code>npm run dev</code>.</p>"
        ),
    )


@app.get("/")
async def serve_root():
    return _serve_frontend_index()


@app.get("/{full_path:path}")
async def serve_spa(full_path: str):
    if full_path.startswith("api/") or full_path == "api":
        raise HTTPException(status_code=404, detail="API route not found")

    if FRONTEND_DIST_DIR.is_dir():
        dist_root = FRONTEND_DIST_DIR.resolve()
        candidate = (dist_root / full_path).resolve()
        try:
            candidate.relative_to(dist_root)
        except ValueError:
            raise HTTPException(status_code=404, detail="Not found")

        if candidate.is_file():
            return FileResponse(candidate)

    return _serve_frontend_index()


if __name__ == "__main__":
    uvicorn.run(
        "app:app",
        host="127.0.0.1",
        port=8000,
        reload=True,
    )
