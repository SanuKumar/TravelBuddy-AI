from collections.abc import Iterator
import json
import logging
import operator
import os
import re
import threading
import time
from typing import Annotated, Any, Literal, TypedDict
from urllib.parse import urlparse
import uuid

import certifi
from dotenv import load_dotenv
from langchain_core.messages import (
    AIMessage,
    AnyMessage,
    HumanMessage,
    SystemMessage,
)
from langchain_groq import ChatGroq
from langgraph.checkpoint.postgres import PostgresSaver
from langgraph.graph import END, START, StateGraph
from psycopg.rows import dict_row
from psycopg.types.json import Jsonb
from psycopg_pool import ConnectionPool
from pydantic import BaseModel, Field, ValidationError

from tools.flight_tool import search_flights
from tools.tavily_tool import (
    parse_hotels_from_markdown,
    tavily_search,
    tavily_search_destination_photos,
    tavily_search_hotels,
)

_DEFAULT_TAVILY_SEARCH = tavily_search

load_dotenv()

logger = logging.getLogger(__name__)

if os.getenv("LANGSMITH_API_KEY") or os.getenv("LANGCHAIN_API_KEY"):
    os.environ.setdefault("LANGSMITH_TRACING", "true")

os.environ["SSL_CERT_FILE"] = certifi.where()
os.environ["REQUESTS_CA_BUNDLE"] = certifi.where()

LOCAL_DB_HOSTS = {"localhost", "127.0.0.1", "postgres", "db", "host.docker.internal"}

IntentType = Literal["full_plan", "refine_itinerary", "update_hotels", "update_flights"]

NODE_LABELS: dict[str, str] = {
    "router_agent": "Analyzing Request & Route",
    "flight_agent": "Searching Live Flights",
    "hotel_agent": "Researching Hotels",
    "itinerary_agent": "Building Day-by-Day Itinerary",
    "final_agent": "Synthesizing Final Travel Plan",
}


def get_database_url() -> str:
    database_url = os.getenv("DATABASE_URL")

    if not database_url:
        raise ValueError(
            "DATABASE_URL is missing. Please add your PostgreSQL connection URL to .env"
        )

    if "sslmode=" not in database_url:
        parsed = urlparse(database_url)
        host = (parsed.hostname or "").lower()
        if host and host not in LOCAL_DB_HOSTS:
            separator = "&" if "?" in database_url else "?"
            database_url = f"{database_url}{separator}sslmode=require"

    return database_url


# =========================
# LLM (Lazy Initialization)
# =========================

_llm: ChatGroq | None = None
_llm_lock = threading.Lock()


def get_llm() -> ChatGroq:
    global _llm
    if _llm is None:
        with _llm_lock:
            if _llm is None:
                api_key = os.getenv("GROQ_API_KEY")
                if not api_key:
                    raise ValueError(
                        "GROQ_API_KEY is missing. Please add it to your .env file."
                    )
                model_name = os.getenv("GROQ_MODEL", "openai/gpt-oss-120b")
                _llm = ChatGroq(model=model_name, api_key=api_key)
    return _llm


# =========================
# Custom Reducers (Parallel Fan-Out Safe + Per-Turn Reset)
# =========================


def _merge_counter(current: int, update: int) -> int:
    """Reset when update < 0 (sentinel from router_agent), otherwise add."""
    if update < 0:
        return 0
    return (current or 0) + update


def _merge_timings(
    current: dict[str, float], update: dict[str, float]
) -> dict[str, float]:
    """Merge node duration timings safely across parallel branches."""
    if not update:
        return current or {}
    if update.get("__reset__"):
        return {k: v for k, v in update.items() if k != "__reset__"}
    merged = dict(current or {})
    merged.update(update)
    return merged


def _merge_token_usage(
    current: dict[str, int], update: dict[str, int]
) -> dict[str, int]:
    """Accumulate prompt/completion/total tokens safely across parallel branches."""
    if not update:
        return current or {"prompt_tokens": 0, "completion_tokens": 0, "total_tokens": 0}
    if update.get("__reset__"):
        return {"prompt_tokens": 0, "completion_tokens": 0, "total_tokens": 0}

    base = dict(
        current or {"prompt_tokens": 0, "completion_tokens": 0, "total_tokens": 0}
    )
    for key in ("prompt_tokens", "completion_tokens", "total_tokens"):
        base[key] = base.get(key, 0) + int(update.get(key, 0))
    return base


def _extract_token_usage(response: Any) -> dict[str, int]:
    usage = getattr(response, "usage_metadata", None)
    if isinstance(usage, dict):
        prompt = int(usage.get("input_tokens") or usage.get("prompt_tokens") or 0)
        completion = int(
            usage.get("output_tokens") or usage.get("completion_tokens") or 0
        )
        total = int(usage.get("total_tokens") or (prompt + completion))
        return {
            "prompt_tokens": prompt,
            "completion_tokens": completion,
            "total_tokens": total,
        }

    meta = getattr(response, "response_metadata", None)
    if isinstance(meta, dict):
        token_usage = meta.get("token_usage") or meta.get("usage") or {}
        if isinstance(token_usage, dict):
            prompt = int(token_usage.get("prompt_tokens") or 0)
            completion = int(token_usage.get("completion_tokens") or 0)
            total = int(token_usage.get("total_tokens") or (prompt + completion))
            return {
                "prompt_tokens": prompt,
                "completion_tokens": completion,
                "total_tokens": total,
            }

    return {"prompt_tokens": 0, "completion_tokens": 0, "total_tokens": 0}


# =========================
# Structured Budget Schema & Parser
# =========================


class BudgetItem(BaseModel):
    category: str = Field(..., min_length=1, max_length=60)
    amount: float = Field(..., ge=0)
    notes: str = Field(default="", max_length=200)


class BudgetBreakdown(BaseModel):
    currency: str = Field(default="USD", max_length=12)
    target_budget: float | None = Field(default=None, ge=0)
    total_estimated: float = Field(..., ge=0)
    items: list[BudgetItem] = Field(default_factory=list)


_BUDGET_BLOCK_RE = re.compile(
    r"```budget-json\s*(\{.*?\})\s*```",
    re.DOTALL | re.IGNORECASE,
)


def parse_budget_from_answer(raw_answer: str) -> tuple[str, dict[str, Any] | None]:
    """Extract and validate an embedded ```budget-json``` block, returning clean Markdown + dict."""
    if not raw_answer:
        return "", None

    match = _BUDGET_BLOCK_RE.search(raw_answer)
    if not match:
        return raw_answer.strip(), None

    clean_markdown = (
        raw_answer[: match.start()].rstrip() + "\n" + raw_answer[match.end() :].lstrip()
    ).strip()

    try:
        parsed_json = json.loads(match.group(1))
        items = parsed_json.get("items") or []
        if "total_estimated" not in parsed_json and items:
            parsed_json["total_estimated"] = round(
                sum(float(item.get("amount", 0) or 0) for item in items), 2
            )
        budget = BudgetBreakdown.model_validate(parsed_json)
        return clean_markdown, budget.model_dump()
    except (json.JSONDecodeError, ValidationError, TypeError, ValueError) as exc:
        logger.warning("Failed to parse budget-json block: %s", exc)
        return clean_markdown, None


def derive_trip_title(query: str) -> str:
    cleaned = " ".join(query.strip().split())
    if not cleaned:
        return "Untitled Trip"
    cleaned = re.sub(r"^(plan\s+(a|an|me\s+a)?\s*)", "", cleaned, flags=re.IGNORECASE)
    cleaned = cleaned[0].upper() + cleaned[1:] if cleaned else "Untitled Trip"
    return cleaned[:77].rstrip() + "..." if len(cleaned) > 80 else cleaned


# =========================
# State
# =========================


class TravelState(TypedDict):
    messages: Annotated[list[AnyMessage], operator.add]
    user_query: str
    intent: str
    flight_results: str
    hotel_results: str
    hotel_items: list[dict[str, Any]]
    trip_photos: list[dict[str, str]]
    itinerary: str
    final_answer: str
    budget_breakdown: dict[str, Any] | None
    llm_calls: Annotated[int, _merge_counter]
    node_timings: Annotated[dict[str, float], _merge_timings]
    token_usage: Annotated[dict[str, int], _merge_token_usage]


# =========================
# Intent Classification & Routing
# =========================

_NEW_TRIP_PATTERN = re.compile(
    r"\b(new trip|plan a\b|plan an\b|different destination|instead go to|all country flight|global flight)\b",
    re.IGNORECASE,
)
_HOTEL_UPDATE_PATTERN = re.compile(
    r"\b(hotel|hotels|resort|hostel|stay|accommodation|airbnb|boutique|cheaper stay|luxury stay)\b",
    re.IGNORECASE,
)
_FLIGHT_UPDATE_PATTERN = re.compile(
    r"\b(flight|flights|airline|airlines|airport|departure|fly from|route|layover)\b",
    re.IGNORECASE,
)
_ITINERARY_REFINE_PATTERN = re.compile(
    r"\b(day\s*\d+|itinerary|schedule|cheaper|budget|food|restaurant|cafe|activity|activities|sightseeing|shorter|longer|add|remove|swap|change|modify|update|more|less|family|vegan|shopping|nightlife)\b",
    re.IGNORECASE,
)


def classify_intent(user_query: str, has_existing_plan: bool) -> IntentType:
    """Determine which agents should run based on prior thread state and user query."""
    if not has_existing_plan:
        return "full_plan"

    q = user_query.strip()
    if _NEW_TRIP_PATTERN.search(q):
        return "full_plan"

    mentions_hotel = bool(_HOTEL_UPDATE_PATTERN.search(q))
    mentions_flight = bool(_FLIGHT_UPDATE_PATTERN.search(q))

    if mentions_hotel and mentions_flight:
        return "full_plan"
    if mentions_hotel:
        return "update_hotels"
    if mentions_flight:
        return "update_flights"
    if _ITINERARY_REFINE_PATTERN.search(q):
        return "refine_itinerary"

    # Default for short follow-ups on an existing thread: refine the itinerary
    if len(q.split()) <= 18:
        return "refine_itinerary"

    return "full_plan"


def router_agent(state: TravelState):
    start = time.perf_counter()
    has_existing_plan = bool(
        (state.get("itinerary") or "").strip()
        or (state.get("final_answer") or "").strip()
    )
    intent = classify_intent(state["user_query"], has_existing_plan)
    duration = round(time.perf_counter() - start, 3)

    logger.info(
        "router_agent intent=%s has_existing_plan=%s duration_s=%.3f",
        intent,
        has_existing_plan,
        duration,
    )

    return {
        "intent": intent,
        "llm_calls": -1,  # reset per-turn step counter
        "node_timings": {"__reset__": True, "router_agent": duration},
        "token_usage": {"__reset__": True},
    }


def route_after_router(state: TravelState) -> list[str]:
    """Conditional edge supporting parallel fan-out or targeted multi-turn routing."""
    intent = state.get("intent", "full_plan")
    if intent == "refine_itinerary":
        return ["itinerary_agent"]
    if intent == "update_hotels":
        return ["hotel_agent"]
    if intent == "update_flights":
        return ["flight_agent"]
    # Parallel fan-out: flight_agent and hotel_agent execute concurrently
    return ["flight_agent", "hotel_agent"]


# =========================
# Agents
# =========================


def flight_agent(state: TravelState):
    start = time.perf_counter()
    query = state["user_query"]
    flight_data = search_flights(query)
    duration = round(time.perf_counter() - start, 3)

    return {
        "flight_results": flight_data,
        "messages": [AIMessage(content="Flight results fetched.")],
        "llm_calls": 1,
        "node_timings": {"flight_agent": duration},
    }


def _merge_unique_photos(
    *photo_lists: list[dict[str, str]], limit: int = 10
) -> list[dict[str, str]]:
    seen: set[str] = set()
    merged: list[dict[str, str]] = []
    for plist in photo_lists:
        for photo in plist or []:
            url = (photo.get("url") or "").strip() if isinstance(photo, dict) else ""
            if not url or url in seen:
                continue
            seen.add(url)
            merged.append(
                {
                    "url": url,
                    "caption": str(photo.get("caption") or "").strip(),
                }
            )
            if len(merged) >= limit:
                return merged
    return merged


def hotel_agent(state: TravelState):
    start = time.perf_counter()
    query = f"Best hotels for {state['user_query']}"
    trip_photos: list[dict[str, str]] = []
    if tavily_search is _DEFAULT_TAVILY_SEARCH:
        hotel_payload = tavily_search_hotels(query, max_results=6)
        hotel_results = hotel_payload["markdown"]
        hotel_items = hotel_payload["hotels"]
        dest_photos = tavily_search_destination_photos(state["user_query"], limit=6)
        trip_photos = _merge_unique_photos(
            dest_photos, hotel_payload.get("photos") or [], limit=10
        )
    else:
        hotel_results = tavily_search(query)
        hotel_items = parse_hotels_from_markdown(hotel_results, query=query)
    duration = round(time.perf_counter() - start, 3)

    return {
        "hotel_results": hotel_results,
        "hotel_items": hotel_items,
        "trip_photos": trip_photos,
        "messages": [AIMessage(content="Hotel information fetched.")],
        "llm_calls": 1,
        "node_timings": {"hotel_agent": duration},
    }


def _format_recent_context(state: TravelState) -> str:
    previous_itinerary = (state.get("itinerary") or "").strip()
    if state.get("intent") == "full_plan" or not previous_itinerary:
        return ""

    prior_requests = [
        m.content
        for m in state.get("messages", [])[:-1]
        if isinstance(m, HumanMessage) and isinstance(m.content, str)
    ][-3:]

    history_block = "\n".join(f"- {req}" for req in prior_requests)
    return (
        f"\nPrevious User Requests in This Trip Thread:\n{history_block or '(none)'}\n\n"
        f"Previous Itinerary (update this according to the latest request):\n{previous_itinerary}\n"
    )


def itinerary_agent(state: TravelState):
    start = time.perf_counter()
    prior_context = _format_recent_context(state)
    prompt = f"""
Create or refine a complete travel itinerary.

Latest User Request:
{state['user_query']}
{prior_context}
Flight Results:
{state.get('flight_results') or 'Not queried in this step.'}

Hotel Results:
{state.get('hotel_results') or 'Not queried in this step.'}

Make the itinerary practical, budget-aware, and easy to follow. If refining a previous itinerary, preserve parts the user did not ask to change.
"""

    response = get_llm().invoke(
        [
            SystemMessage(content="You are an expert travel planner."),
            HumanMessage(content=prompt),
        ]
    )
    duration = round(time.perf_counter() - start, 3)

    return {
        "itinerary": response.content,
        "messages": [response],
        "llm_calls": 1,
        "node_timings": {"itinerary_agent": duration},
        "token_usage": _extract_token_usage(response),
    }


def final_agent(state: TravelState):
    start = time.perf_counter()
    final_prompt = f"""
Generate the final travel response for the user.

User Request:
{state['user_query']}

Routing Mode:
{state.get('intent', 'full_plan')}

Flights:
{state.get('flight_results') or 'No flight data available.'}

Hotels:
{state.get('hotel_results') or 'No hotel data available.'}

Itinerary:
{state.get('itinerary') or 'No itinerary available.'}

Format the final answer beautifully using these sections:

1. Trip Summary
2. Flight Information
3. Hotel Suggestions
4. Day-by-Day Itinerary
5. Estimated Budget
6. Final Recommendations

Important:
- Be clear and practical.
- Mention that live flight API may not provide ticket prices if pricing is unavailable.
- Keep the response useful for real travel planning.
- At the very end of your response, append a machine-readable JSON block wrapped in ```budget-json ... ``` with realistic numeric estimates in the user's requested currency (or USD if unspecified):
```budget-json
{{
  "currency": "USD",
  "target_budget": 1500,
  "total_estimated": 1380,
  "items": [
    {{"category": "Flights", "amount": 550, "notes": "Round-trip estimate"}},
    {{"category": "Accommodation", "amount": 420, "notes": "Mid-range hotels"}},
    {{"category": "Food & Dining", "amount": 180, "notes": "Daily meals & cafes"}},
    {{"category": "Activities", "amount": 130, "notes": "Attractions & passes"}},
    {{"category": "Local Transport", "amount": 100, "notes": "Rail, metro & transfers"}}
  ]
}}
```
Set `"target_budget"` to `null` if the user did not specify a budget.
"""

    response = get_llm().invoke(
        [
            SystemMessage(
                content="You are a professional AI travel booking assistant."
            ),
            HumanMessage(content=final_prompt),
        ]
    )
    duration = round(time.perf_counter() - start, 3)
    clean_answer, budget_breakdown = parse_budget_from_answer(response.content)

    return {
        "final_answer": clean_answer,
        "budget_breakdown": budget_breakdown,
        "messages": [AIMessage(content=clean_answer)],
        "llm_calls": 1,
        "node_timings": {"final_agent": duration},
        "token_usage": _extract_token_usage(response),
    }


# =========================
# Build Graph (Parallel Fan-Out + Conditional Routing)
# =========================


def build_travel_graph() -> StateGraph:
    builder = StateGraph(TravelState)

    builder.add_node("router_agent", router_agent)
    builder.add_node("flight_agent", flight_agent)
    builder.add_node("hotel_agent", hotel_agent)
    builder.add_node("itinerary_agent", itinerary_agent)
    builder.add_node("final_agent", final_agent)

    builder.add_edge(START, "router_agent")
    builder.add_conditional_edges(
        "router_agent",
        route_after_router,
        ["flight_agent", "hotel_agent", "itinerary_agent"],
    )

    # Both parallel branches converge into itinerary_agent
    builder.add_edge("flight_agent", "itinerary_agent")
    builder.add_edge("hotel_agent", "itinerary_agent")
    builder.add_edge("itinerary_agent", "final_agent")
    builder.add_edge("final_agent", END)

    return builder


# =========================
# Managed PostgreSQL Pool & Checkpointer Lifecycle
# =========================

_pool: ConnectionPool | None = None
_travel_graph = None
_graph_lock = threading.Lock()


_TRIPS_TABLE_STATEMENTS = [
    """
    CREATE TABLE IF NOT EXISTS travel_users (
        id TEXT PRIMARY KEY,
        email TEXT UNIQUE NOT NULL,
        name TEXT NOT NULL,
        password_hash TEXT NOT NULL,
        created_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
    )
    """,
    """
    CREATE TABLE IF NOT EXISTS travel_trips (
        thread_id TEXT PRIMARY KEY,
        owner_id TEXT NOT NULL DEFAULT 'legacy',
        title TEXT NOT NULL,
        last_query TEXT NOT NULL,
        answer TEXT NOT NULL,
        flight_results TEXT NOT NULL DEFAULT '',
        hotel_results TEXT NOT NULL DEFAULT '',
        hotel_items JSONB,
        trip_photos JSONB,
        itinerary TEXT NOT NULL DEFAULT '',
        budget_breakdown JSONB,
        intent TEXT NOT NULL DEFAULT 'full_plan',
        llm_calls INTEGER NOT NULL DEFAULT 0,
        node_timings JSONB,
        token_usage JSONB,
        total_duration_s DOUBLE PRECISION,
        turns INTEGER NOT NULL DEFAULT 1,
        created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
        updated_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
    )
    """,
    "ALTER TABLE travel_trips ADD COLUMN IF NOT EXISTS hotel_items JSONB",
    "ALTER TABLE travel_trips ADD COLUMN IF NOT EXISTS trip_photos JSONB",
    "ALTER TABLE travel_trips ADD COLUMN IF NOT EXISTS owner_id TEXT NOT NULL DEFAULT 'legacy'",
    "CREATE INDEX IF NOT EXISTS idx_travel_trips_updated_at ON travel_trips (updated_at DESC)",
    "CREATE INDEX IF NOT EXISTS idx_travel_trips_owner_updated ON travel_trips (owner_id, updated_at DESC)",
]


def _ensure_trips_table(pool: ConnectionPool) -> None:
    with pool.connection() as conn:
        with conn.cursor() as cur:
            for statement in _TRIPS_TABLE_STATEMENTS:
                cur.execute(statement)


def _extract_trip_from_checkpoint_state(
    thread_id: str, values: dict[str, Any]
) -> tuple[dict[str, Any], str] | None:
    """Convert a LangGraph checkpoint state dict into a travel_trips payload."""
    if not values:
        return None

    messages = values.get("messages") or []
    user_query = (values.get("user_query") or "").strip()
    if not user_query:
        for msg in messages:
            if isinstance(msg, HumanMessage) and isinstance(msg.content, str):
                user_query = msg.content.strip()
                break

    raw_answer = (values.get("final_answer") or "").strip()
    if not raw_answer:
        for msg in reversed(messages):
            if isinstance(msg, AIMessage) and isinstance(msg.content, str):
                candidate = msg.content.strip()
                if candidate and candidate not in (
                    "Flight results fetched.",
                    "Hotel information fetched.",
                ):
                    raw_answer = candidate
                    break

    if not user_query and not raw_answer:
        return None

    clean_answer, parsed_budget = parse_budget_from_answer(raw_answer)
    budget_breakdown = values.get("budget_breakdown") or parsed_budget
    hotel_results = values.get("hotel_results") or ""
    hotel_items = values.get("hotel_items") or parse_hotels_from_markdown(
        hotel_results, query=user_query
    )

    human_turns = sum(1 for m in messages if isinstance(m, HumanMessage)) or 1

    payload = {
        "thread_id": thread_id,
        "intent": values.get("intent", "full_plan"),
        "answer": clean_answer or raw_answer,
        "flight_results": values.get("flight_results") or "",
        "hotel_results": hotel_results,
        "hotel_items": hotel_items,
        "itinerary": values.get("itinerary") or "",
        "budget_breakdown": budget_breakdown,
        "llm_calls": int(values.get("llm_calls") or 0),
        "node_timings": values.get("node_timings") or {},
        "token_usage": values.get("token_usage") or {},
        "total_duration_s": None,
        "turns": human_turns,
    }
    return payload, (user_query or "Saved Travel Plan")


def backfill_trips_from_checkpoints(limit: int = 50) -> int:
    """Import any pre-existing LangGraph checkpoint threads missing from travel_trips."""
    if _pool is None or _travel_graph is None:
        return 0

    try:
        with _pool.connection() as conn:
            with conn.cursor() as cur:
                cur.execute(
                    """
                    SELECT DISTINCT c.thread_id
                    FROM checkpoints c
                    LEFT JOIN travel_trips t ON t.thread_id = c.thread_id
                    WHERE t.thread_id IS NULL
                    LIMIT %s
                    """,
                    (limit,),
                )
                missing_ids = [row["thread_id"] for row in cur.fetchall() if row.get("thread_id")]
    except Exception as exc:
        logger.debug("Skipping checkpoint backfill: %s", exc)
        return 0

    imported = 0
    for tid in missing_ids:
        try:
            snapshot = _travel_graph.get_state({"configurable": {"thread_id": tid}})
            values = snapshot.values if snapshot else {}
            extracted = _extract_trip_from_checkpoint_state(tid, values)
            if extracted:
                payload, query_text = extracted
                save_trip_record(payload, query_text, owner_id="legacy")
                imported += 1
        except Exception as exc:
            logger.warning("Failed to backfill checkpoint thread %s: %s", tid, exc)

    if imported:
        logger.info("Backfilled %d existing trip(s) from LangGraph checkpoints", imported)
    return imported


def init_travel_graph():
    """Initialize the PostgreSQL connection pool and compile the LangGraph workflow."""
    global _pool, _travel_graph
    if _travel_graph is not None:
        return _travel_graph

    with _graph_lock:
        if _travel_graph is not None:
            return _travel_graph

        database_url = get_database_url()
        min_size = int(os.getenv("DB_POOL_MIN_SIZE", "1"))
        max_size = int(os.getenv("DB_POOL_MAX_SIZE", "10"))

        _pool = ConnectionPool(
            conninfo=database_url,
            min_size=min_size,
            max_size=max_size,
            open=True,
            check=ConnectionPool.check_connection,
            kwargs={
                "autocommit": True,
                "prepare_threshold": 0,
                "row_factory": dict_row,
            },
        )

        checkpointer = PostgresSaver(_pool)
        checkpointer.setup()
        _ensure_trips_table(_pool)

        _travel_graph = build_travel_graph().compile(checkpointer=checkpointer)
        backfill_trips_from_checkpoints()
        logger.info(
            "Initialized LangGraph workflow with PostgreSQL connection pool (min=%d, max=%d)",
            min_size,
            max_size,
        )
        return _travel_graph


def close_travel_graph() -> None:
    """Close the PostgreSQL connection pool cleanly on application shutdown."""
    global _pool, _travel_graph
    with _graph_lock:
        if _pool is not None:
            _pool.close()
            _pool = None
            logger.info("Closed PostgreSQL connection pool")
        _travel_graph = None


def check_db_health() -> tuple[bool, str]:
    """Verify PostgreSQL connectivity for readiness probes."""
    if _pool is None:
        try:
            init_travel_graph()
        except Exception as exc:
            return False, str(exc)

    try:
        with _pool.connection() as conn:
            with conn.cursor() as cur:
                cur.execute("SELECT 1")
                cur.fetchone()
        return True, "connected"
    except Exception as exc:
        logger.warning("Database readiness check failed: %s", exc)
        return False, str(exc)


# =========================
# User Accounts & Ownership Repository (PostgreSQL)
# =========================


def create_user(name: str, email: str, password_hash: str) -> dict[str, Any]:
    """Create a new user account and return public user fields."""
    if _pool is None:
        init_travel_graph()
    if _pool is None:
        raise RuntimeError("Database connection pool is not initialized")

    user_id = f"usr_{uuid.uuid4().hex}"
    normalized_email = email.strip().lower()
    clean_name = " ".join(name.strip().split())

    with _pool.connection() as conn:
        with conn.cursor() as cur:
            cur.execute(
                """
                INSERT INTO travel_users (id, email, name, password_hash)
                VALUES (%s, %s, %s, %s)
                RETURNING id, email, name, created_at
                """,
                (user_id, normalized_email, clean_name, password_hash),
            )
            row = cur.fetchone()

    item = dict(row)
    if item.get("created_at") is not None:
        item["created_at"] = item["created_at"].isoformat()
    return item


def get_user_by_email(email: str) -> dict[str, Any] | None:
    """Look up a user record (including password_hash) by email."""
    if _pool is None:
        init_travel_graph()
    if _pool is None:
        return None

    normalized_email = email.strip().lower()
    with _pool.connection() as conn:
        with conn.cursor() as cur:
            cur.execute(
                """
                SELECT id, email, name, password_hash, created_at
                FROM travel_users
                WHERE email = %s
                """,
                (normalized_email,),
            )
            row = cur.fetchone()

    if not row:
        return None
    item = dict(row)
    if item.get("created_at") is not None:
        item["created_at"] = item["created_at"].isoformat()
    return item


def get_user_by_id(
    user_id: str, include_password: bool = False
) -> dict[str, Any] | None:
    """Return profile fields for a user ID (optionally including password_hash)."""
    if _pool is None:
        init_travel_graph()
    if _pool is None:
        return None

    columns = (
        "id, email, name, password_hash, created_at"
        if include_password
        else "id, email, name, created_at"
    )
    with _pool.connection() as conn:
        with conn.cursor() as cur:
            cur.execute(
                f"SELECT {columns} FROM travel_users WHERE id = %s",
                (user_id,),
            )
            row = cur.fetchone()

    if not row:
        return None
    item = dict(row)
    if item.get("created_at") is not None:
        item["created_at"] = item["created_at"].isoformat()
    return item


def update_user_profile(
    user_id: str,
    *,
    name: str | None = None,
    email: str | None = None,
    password_hash: str | None = None,
) -> dict[str, Any] | None:
    """Update an authenticated user's name, email, and/or password hash."""
    if _pool is None:
        init_travel_graph()
    if _pool is None:
        return None

    updates: list[str] = []
    params: list[Any] = []

    if name is not None:
        updates.append("name = %s")
        params.append(" ".join(name.strip().split()))
    if email is not None:
        updates.append("email = %s")
        params.append(email.strip().lower())
    if password_hash is not None:
        updates.append("password_hash = %s")
        params.append(password_hash)

    if not updates:
        return get_user_by_id(user_id)

    params.append(user_id)
    with _pool.connection() as conn:
        with conn.cursor() as cur:
            cur.execute(
                f"""
                UPDATE travel_users
                SET {", ".join(updates)}
                WHERE id = %s
                RETURNING id, email, name, created_at
                """,
                tuple(params),
            )
            row = cur.fetchone()

    if not row:
        return None
    item = dict(row)
    if item.get("created_at") is not None:
        item["created_at"] = item["created_at"].isoformat()
    return item


def migrate_guest_trips(guest_owner_id: str | None, user_id: str) -> int:
    """Transfer trips created under a guest session cookie to an authenticated user."""
    if not guest_owner_id or guest_owner_id == user_id or not guest_owner_id.startswith("guest_"):
        return 0
    if _pool is None:
        init_travel_graph()
    if _pool is None:
        return 0

    try:
        with _pool.connection() as conn:
            with conn.cursor() as cur:
                cur.execute(
                    """
                    UPDATE travel_trips
                    SET owner_id = %s, updated_at = NOW()
                    WHERE owner_id = %s
                    """,
                    (user_id, guest_owner_id),
                )
                return cur.rowcount or 0
    except Exception as exc:
        logger.warning(
            "Failed to migrate guest trips from %s to %s: %s",
            guest_owner_id,
            user_id,
            exc,
        )
        return 0


def is_thread_owned_by_other(thread_id: str | None, owner_id: str) -> bool:
    """Return True if thread_id already exists and belongs to a different owner."""
    if not thread_id or _pool is None:
        return False
    try:
        with _pool.connection() as conn:
            with conn.cursor() as cur:
                cur.execute(
                    "SELECT owner_id FROM travel_trips WHERE thread_id = %s",
                    (thread_id,),
                )
                row = cur.fetchone()
        if not row:
            return False
        return row.get("owner_id") != owner_id
    except Exception:
        return False


# =========================
# Saved Trips Repository (PostgreSQL)
# =========================


def save_trip_record(
    payload: dict[str, Any],
    user_query: str,
    owner_id: str = "legacy",
) -> None:
    """Persist or update trip metadata scoped to owner_id."""
    if _pool is None:
        return

    title = derive_trip_title(user_query)
    initial_turns = max(1, int(payload.get("turns") or 1))
    params = {
        "thread_id": payload["thread_id"],
        "owner_id": owner_id or "legacy",
        "title": title,
        "last_query": user_query,
        "answer": payload.get("answer", ""),
        "flight_results": payload.get("flight_results", ""),
        "hotel_results": payload.get("hotel_results", ""),
        "hotel_items": Jsonb(payload.get("hotel_items") or []),
        "trip_photos": Jsonb(payload.get("trip_photos") or []),
        "itinerary": payload.get("itinerary", ""),
        "budget_breakdown": (
            Jsonb(payload["budget_breakdown"])
            if payload.get("budget_breakdown") is not None
            else None
        ),
        "intent": payload.get("intent", "full_plan"),
        "llm_calls": int(payload.get("llm_calls", 0)),
        "node_timings": Jsonb(payload.get("node_timings") or {}),
        "token_usage": Jsonb(payload.get("token_usage") or {}),
        "total_duration_s": payload.get("total_duration_s"),
        "turns": initial_turns,
    }
    upsert_sql = """
        INSERT INTO travel_trips (
            thread_id, owner_id, title, last_query, answer,
            flight_results, hotel_results, hotel_items, trip_photos, itinerary,
            budget_breakdown, intent, llm_calls,
            node_timings, token_usage, total_duration_s, turns
        )
        VALUES (
            %(thread_id)s, %(owner_id)s, %(title)s, %(last_query)s, %(answer)s,
            %(flight_results)s, %(hotel_results)s, %(hotel_items)s, %(trip_photos)s, %(itinerary)s,
            %(budget_breakdown)s, %(intent)s, %(llm_calls)s,
            %(node_timings)s, %(token_usage)s, %(total_duration_s)s, %(turns)s
        )
        ON CONFLICT (thread_id) DO UPDATE SET
            last_query = EXCLUDED.last_query,
            answer = EXCLUDED.answer,
            flight_results = EXCLUDED.flight_results,
            hotel_results = EXCLUDED.hotel_results,
            hotel_items = EXCLUDED.hotel_items,
            trip_photos = EXCLUDED.trip_photos,
            itinerary = EXCLUDED.itinerary,
            budget_breakdown = EXCLUDED.budget_breakdown,
            intent = EXCLUDED.intent,
            llm_calls = EXCLUDED.llm_calls,
            node_timings = EXCLUDED.node_timings,
            token_usage = EXCLUDED.token_usage,
            total_duration_s = EXCLUDED.total_duration_s,
            turns = travel_trips.turns + 1,
            updated_at = NOW()
        WHERE travel_trips.owner_id = EXCLUDED.owner_id
    """

    for attempt in range(2):
        try:
            with _pool.connection() as conn:
                with conn.cursor() as cur:
                    cur.execute(upsert_sql, params)
            return
        except Exception as exc:
            if attempt == 0:
                logger.warning(
                    "Retrying save_trip_record after ensuring travel_trips schema: %s",
                    exc,
                )
                try:
                    _ensure_trips_table(_pool)
                except Exception:
                    pass
            else:
                logger.warning(
                    "Failed to save trip record for %s: %s",
                    payload.get("thread_id"),
                    exc,
                )


def list_trips(owner_id: str, limit: int = 30) -> list[dict[str, Any]]:
    """Return recent saved trips owned by owner_id ordered by most recently updated."""
    if not owner_id:
        return []
    if _pool is None:
        init_travel_graph()
    if _pool is None:
        return []

    safe_limit = max(1, min(int(limit), 100))
    with _pool.connection() as conn:
        with conn.cursor() as cur:
            cur.execute(
                """
                SELECT
                    thread_id, owner_id, title, last_query, intent, turns,
                    budget_breakdown, total_duration_s,
                    created_at, updated_at
                FROM travel_trips
                WHERE owner_id = %s
                ORDER BY updated_at DESC
                LIMIT %s
                """,
                (owner_id, safe_limit),
            )
            rows = cur.fetchall()

    trips = []
    for row in rows:
        item = dict(row)
        for ts_key in ("created_at", "updated_at"):
            if item.get(ts_key) is not None:
                item[ts_key] = item[ts_key].isoformat()
        trips.append(item)
    return trips


def get_trip(thread_id: str, owner_id: str) -> dict[str, Any] | None:
    """Return full saved trip details only if owned by owner_id."""
    if not owner_id:
        return None
    if _pool is None:
        init_travel_graph()
    if _pool is None:
        return None

    with _pool.connection() as conn:
        with conn.cursor() as cur:
            cur.execute(
                """
                SELECT
                    thread_id, owner_id, title, last_query, answer,
                    flight_results, hotel_results, hotel_items, trip_photos, itinerary,
                    budget_breakdown, intent, llm_calls,
                    node_timings, token_usage, total_duration_s,
                    turns, created_at, updated_at
                FROM travel_trips
                WHERE thread_id = %s AND owner_id = %s
                """,
                (thread_id, owner_id),
            )
            row = cur.fetchone()

    if not row:
        return None

    item = dict(row)
    if not item.get("hotel_items") and item.get("hotel_results"):
        item["hotel_items"] = parse_hotels_from_markdown(
            item["hotel_results"], query=item.get("last_query", "")
        )
    for ts_key in ("created_at", "updated_at"):
        if item.get(ts_key) is not None:
            item[ts_key] = item[ts_key].isoformat()
    return item


def delete_trip(thread_id: str, owner_id: str) -> bool:
    """Delete a saved trip and its checkpoints only if owned by owner_id."""
    if not owner_id:
        return False
    if _pool is None:
        init_travel_graph()
    if _pool is None:
        return False

    with _pool.connection() as conn:
        with conn.cursor() as cur:
            cur.execute(
                "DELETE FROM travel_trips WHERE thread_id = %s AND owner_id = %s",
                (thread_id, owner_id),
            )
            deleted = cur.rowcount > 0

            if deleted:
                for table in ("checkpoint_writes", "checkpoint_blobs", "checkpoints"):
                    try:
                        cur.execute(
                            f"DELETE FROM {table} WHERE thread_id = %s", (thread_id,)
                        )
                    except Exception:
                        pass

    return deleted


# =========================
# Execution Helpers (Sync & Streaming)
# =========================


def _planned_nodes_for_intent(intent: str) -> list[str]:
    if intent == "refine_itinerary":
        return ["router_agent", "itinerary_agent", "final_agent"]
    if intent == "update_hotels":
        return ["router_agent", "hotel_agent", "itinerary_agent", "final_agent"]
    if intent == "update_flights":
        return ["router_agent", "flight_agent", "itinerary_agent", "final_agent"]
    return [
        "router_agent",
        "flight_agent",
        "hotel_agent",
        "itinerary_agent",
        "final_agent",
    ]


def _next_active_nodes(node_name: str, intent: str, completed: set[str]) -> list[str]:
    if node_name == "router_agent":
        if intent == "refine_itinerary":
            return ["itinerary_agent"]
        if intent == "update_hotels":
            return ["hotel_agent"]
        if intent == "update_flights":
            return ["flight_agent"]
        return ["flight_agent", "hotel_agent"]

    if node_name in ("flight_agent", "hotel_agent"):
        if intent == "full_plan":
            if {"flight_agent", "hotel_agent"}.issubset(completed):
                return ["itinerary_agent"]
            remaining = [
                n for n in ("flight_agent", "hotel_agent") if n not in completed
            ]
            return remaining
        return ["itinerary_agent"]

    if node_name == "itinerary_agent":
        return ["final_agent"]

    return []


def run_travel_agent(
    user_input: str,
    thread_id: str | None = None,
    owner_id: str = "legacy",
) -> dict[str, Any]:
    graph = init_travel_graph()

    if not thread_id:
        thread_id = f"user_{uuid.uuid4().hex}"

    config = {"configurable": {"thread_id": thread_id}}
    overall_start = time.perf_counter()

    result = graph.invoke(
        {
            "messages": [HumanMessage(content=user_input)],
            "user_query": user_input,
        },
        config=config,
    )

    total_duration_s = round(time.perf_counter() - overall_start, 2)
    final_answer = result.get("final_answer") or result["messages"][-1].content

    hotel_results = result.get("hotel_results", "")
    hotel_items = result.get("hotel_items") or parse_hotels_from_markdown(
        hotel_results, query=user_input
    )

    payload = {
        "thread_id": thread_id,
        "intent": result.get("intent", "full_plan"),
        "answer": final_answer,
        "flight_results": result.get("flight_results", ""),
        "hotel_results": hotel_results,
        "hotel_items": hotel_items,
        "trip_photos": result.get("trip_photos") or [],
        "itinerary": result.get("itinerary", ""),
        "budget_breakdown": result.get("budget_breakdown"),
        "llm_calls": result.get("llm_calls", 0),
        "node_timings": result.get("node_timings", {}),
        "token_usage": result.get(
            "token_usage",
            {"prompt_tokens": 0, "completion_tokens": 0, "total_tokens": 0},
        ),
        "total_duration_s": total_duration_s,
    }
    save_trip_record(payload, user_input, owner_id=owner_id)
    return payload


def stream_travel_agent(
    user_input: str,
    thread_id: str | None = None,
    owner_id: str = "legacy",
) -> Iterator[dict[str, Any]]:
    """Yield live node-level progress events followed by the final result payload."""
    graph = init_travel_graph()

    if not thread_id:
        thread_id = f"user_{uuid.uuid4().hex}"

    config = {"configurable": {"thread_id": thread_id}}
    overall_start = time.perf_counter()

    yield {
        "type": "start",
        "thread_id": thread_id,
        "active_nodes": ["router_agent"],
    }

    intent = "full_plan"
    completed_nodes: set[str] = set()

    for update in graph.stream(
        {
            "messages": [HumanMessage(content=user_input)],
            "user_query": user_input,
        },
        config=config,
        stream_mode="updates",
    ):
        for node_name, node_output in update.items():
            if node_name not in NODE_LABELS:
                continue

            completed_nodes.add(node_name)
            if node_name == "router_agent" and isinstance(node_output, dict):
                intent = node_output.get("intent", "full_plan")

            timings = (
                node_output.get("node_timings", {})
                if isinstance(node_output, dict)
                else {}
            )
            duration_s = timings.get(node_name)

            yield {
                "type": "node_update",
                "node": node_name,
                "label": NODE_LABELS[node_name],
                "status": "completed",
                "intent": intent,
                "duration_s": duration_s,
                "planned_nodes": _planned_nodes_for_intent(intent),
                "active_nodes": _next_active_nodes(node_name, intent, completed_nodes),
            }

    snapshot = graph.get_state(config)
    final_state = snapshot.values if snapshot else {}
    total_duration_s = round(time.perf_counter() - overall_start, 2)

    messages = final_state.get("messages") or []
    fallback_answer = messages[-1].content if messages else ""
    final_answer = final_state.get("final_answer") or fallback_answer

    hotel_results = final_state.get("hotel_results", "")
    hotel_items = final_state.get("hotel_items") or parse_hotels_from_markdown(
        hotel_results, query=user_input
    )

    complete_payload = {
        "success": True,
        "thread_id": thread_id,
        "intent": final_state.get("intent", intent),
        "answer": final_answer,
        "flight_results": final_state.get("flight_results", ""),
        "hotel_results": hotel_results,
        "hotel_items": hotel_items,
        "trip_photos": final_state.get("trip_photos") or [],
        "itinerary": final_state.get("itinerary", ""),
        "budget_breakdown": final_state.get("budget_breakdown"),
        "llm_calls": final_state.get("llm_calls", 0),
        "node_timings": final_state.get("node_timings", {}),
        "token_usage": final_state.get(
            "token_usage",
            {"prompt_tokens": 0, "completion_tokens": 0, "total_tokens": 0},
        ),
        "total_duration_s": total_duration_s,
    }
    save_trip_record(complete_payload, user_input, owner_id=owner_id)

    yield {
        "type": "complete",
        "data": complete_payload,
    }
