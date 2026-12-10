import json

import pytest
from fastapi.testclient import TestClient

import app as app_module


@pytest.fixture
def client(monkeypatch):
    monkeypatch.setattr(app_module, "init_travel_graph", lambda: None)
    monkeypatch.setattr(app_module, "close_travel_graph", lambda: None)
    monkeypatch.setattr(app_module, "check_db_health", lambda: (True, "connected"))
    app_module.rate_limiter.reset()
    app_module.rate_limiter.max_requests = 20

    with TestClient(app_module.app) as test_client:
        yield test_client


def test_health_endpoint_and_request_id(client):
    response = client.get("/health", headers={"X-Request-ID": "req-abc-123"})
    assert response.status_code == 200
    assert response.json()["status"] == "ok"
    assert response.headers["X-Request-ID"] == "req-abc-123"


def test_readiness_endpoint_ready_and_degraded(client, monkeypatch):
    res_ok = client.get("/health/ready")
    assert res_ok.status_code == 200
    assert res_ok.json()["status"] == "ready"
    assert res_ok.json()["dependencies"]["postgres"]["ok"] is True

    monkeypatch.setattr(
        app_module, "check_db_health", lambda: (False, "connection refused")
    )
    res_fail = client.get("/health/ready")
    assert res_fail.status_code == 503
    assert res_fail.json()["status"] == "degraded"


def test_travel_planner_validation_and_success(client, monkeypatch):
    empty_res = client.post("/api/travel", json={"message": "   "})
    assert empty_res.status_code == 400
    assert empty_res.json()["success"] is False

    def fake_run(user_input: str, thread_id: str | None = None, owner_id: str = "legacy"):
        return {
            "thread_id": thread_id or "thread_123",
            "intent": "full_plan",
            "answer": f"# Plan\n{user_input}",
            "flight_results": "Flight info",
            "hotel_results": "Hotel info",
            "hotel_items": [],
            "itinerary": "Day 1",
            "llm_calls": 4,
            "node_timings": {"flight_agent": 0.3, "hotel_agent": 0.4},
            "token_usage": {"prompt_tokens": 50, "completion_tokens": 50, "total_tokens": 100},
            "total_duration_s": 1.2,
        }

    monkeypatch.setattr(app_module, "run_travel_agent", fake_run)
    monkeypatch.setattr(app_module, "is_thread_owned_by_other", lambda tid, oid: False)

    ok_res = client.post(
        "/api/travel",
        json={"message": "Plan a 3 day trip to Kyoto", "thread_id": "t-1"},
    )
    assert ok_res.status_code == 200
    body = ok_res.json()
    assert body["success"] is True
    assert body["thread_id"] == "t-1"
    assert body["intent"] == "full_plan"
    assert body["llm_calls"] == 4
    assert body["token_usage"]["total_tokens"] == 100


def test_travel_planner_stream_sse_events(client, monkeypatch):
    empty_res = client.post("/api/travel/stream", json={"message": "  "})
    assert empty_res.status_code == 400

    def fake_stream(user_input: str, thread_id: str | None = None, owner_id: str = "legacy"):
        yield {
            "type": "start",
            "thread_id": thread_id or "stream_t1",
            "active_nodes": ["router_agent"],
        }
        yield {
            "type": "node_update",
            "node": "router_agent",
            "label": "Analyzing Request & Route",
            "status": "completed",
            "intent": "full_plan",
            "duration_s": 0.01,
            "planned_nodes": [
                "router_agent",
                "flight_agent",
                "hotel_agent",
                "itinerary_agent",
                "final_agent",
            ],
            "active_nodes": ["flight_agent", "hotel_agent"],
        }
        yield {
            "type": "complete",
            "data": {
                "success": True,
                "thread_id": thread_id or "stream_t1",
                "intent": "full_plan",
                "answer": f"# Plan\n{user_input}",
                "flight_results": "Flight info",
                "hotel_results": "Hotel info",
                "itinerary": "Day 1",
                "llm_calls": 4,
                "node_timings": {"router_agent": 0.01},
                "token_usage": {"prompt_tokens": 10, "completion_tokens": 20, "total_tokens": 30},
                "total_duration_s": 0.5,
            },
        }

    monkeypatch.setattr(app_module, "stream_travel_agent", fake_stream)

    response = client.post(
        "/api/travel/stream",
        json={"message": "Plan 4 days in Seoul"},
    )
    assert response.status_code == 200
    assert response.headers["content-type"].startswith("text/event-stream")

    events = [
        json.loads(line.removeprefix("data: "))
        for line in response.text.splitlines()
        if line.startswith("data: ")
    ]
    assert [e["type"] for e in events] == ["start", "node_update", "complete"]
    assert events[1]["active_nodes"] == ["flight_agent", "hotel_agent"]
    assert events[2]["data"]["success"] is True
    assert events[2]["data"]["thread_id"] == "stream_t1"


def test_rate_limiting_returns_429(client, monkeypatch):
    app_module.rate_limiter.max_requests = 2
    app_module.rate_limiter.reset()

    monkeypatch.setattr(
        app_module,
        "run_travel_agent",
        lambda user_input, thread_id=None, owner_id="legacy": {
            "thread_id": "t",
            "intent": "full_plan",
            "answer": "ok",
            "flight_results": "",
            "hotel_results": "",
            "hotel_items": [],
            "itinerary": "",
            "llm_calls": 1,
            "node_timings": {},
            "token_usage": {},
            "total_duration_s": 0.1,
        },
    )

    assert client.post("/api/travel", json={"message": "Trip 1"}).status_code == 200
    assert client.post("/api/travel", json={"message": "Trip 2"}).status_code == 200

    limited = client.post("/api/travel", json={"message": "Trip 3"})
    assert limited.status_code == 429
    assert "Retry-After" in limited.headers
    assert limited.json()["success"] is False


def test_unknown_api_route_returns_404(client):
    response = client.get("/api/does-not-exist")
    assert response.status_code == 404


def test_saved_trips_crud_endpoints(client, monkeypatch):
    sample_trip = {
        "thread_id": "user_abc",
        "title": "7 days Japan trip",
        "last_query": "Plan a 7 days Japan trip",
        "answer": "# Japan Plan",
        "flight_results": "NH840",
        "hotel_results": "Shinjuku Hotel",
        "itinerary": "Day 1: Tokyo",
        "budget_breakdown": {"currency": "USD", "total_estimated": 1500, "items": []},
        "intent": "full_plan",
        "llm_calls": 4,
        "turns": 1,
    }

    monkeypatch.setattr(app_module, "list_trips", lambda owner_id, limit=30: [sample_trip])
    monkeypatch.setattr(
        app_module,
        "get_trip",
        lambda tid, owner_id: sample_trip if tid == "user_abc" else None,
    )
    monkeypatch.setattr(
        app_module,
        "delete_trip",
        lambda tid, owner_id: tid == "user_abc",
    )

    list_res = client.get("/api/trips")
    assert list_res.status_code == 200
    assert len(list_res.json()["trips"]) == 1

    get_res = client.get("/api/trips/user_abc")
    assert get_res.status_code == 200
    assert get_res.json()["trip"]["title"] == "7 days Japan trip"

    assert client.get("/api/trips/missing").status_code == 404

    del_res = client.delete("/api/trips/user_abc")
    assert del_res.status_code == 200
    assert del_res.json()["success"] is True

    assert client.delete("/api/trips/missing").status_code == 404


def test_hotel_search_and_trip_hotels_endpoints(client, monkeypatch):
    assert client.get("/api/hotels/search?q=").status_code == 400

    sample_hotels = [
        {
            "id": "htl_1234567890",
            "name": "Hotel Gracery Shinjuku",
            "url": "https://example.com/gracery",
            "source_domain": "example.com",
            "summary": "Iconic central hotel in Shinjuku with Wi-Fi.",
            "details": "Iconic central hotel in Shinjuku with Wi-Fi and metro access.",
            "match_score": 93,
            "price_tier": "Mid-Range",
            "amenities": ["Wi-Fi", "Central Location"],
            "query": "Best hotels in Tokyo",
        }
    ]
    monkeypatch.setattr(
        app_module,
        "tavily_search_hotels",
        lambda query, max_results=8: {"hotels": sample_hotels, "markdown": ""},
    )

    search_res = client.get("/api/hotels/search?q=Tokyo&limit=5")
    assert search_res.status_code == 200
    assert search_res.json()["success"] is True
    assert search_res.json()["hotels"][0]["id"] == "htl_1234567890"

    monkeypatch.setattr(
        app_module,
        "get_trip",
        lambda tid, owner_id: {
            "thread_id": tid,
            "title": "Tokyo Trip",
            "hotel_items": sample_hotels,
        }
        if tid == "user_tokyo"
        else None,
    )
    trip_hotels_res = client.get("/api/trips/user_tokyo/hotels")
    assert trip_hotels_res.status_code == 200
    assert len(trip_hotels_res.json()["hotels"]) == 1
    assert client.get("/api/trips/missing/hotels").status_code == 404


def test_auth_register_login_logout_and_idor_protection(client, monkeypatch):
    users_db = {}

    def fake_get_by_email(email: str):
        return users_db.get(email.lower())

    def fake_create_user(name: str, email: str, password_hash: str):
        user = {
            "id": f"usr_{len(users_db) + 1}",
            "name": name,
            "email": email.lower(),
            "password_hash": password_hash,
            "created_at": "2026-12-10T00:00:00Z",
        }
        users_db[email.lower()] = user
        return {k: v for k, v in user.items() if k != "password_hash"}

    monkeypatch.setattr(app_module, "get_user_by_email", fake_get_by_email)
    monkeypatch.setattr(app_module, "create_user", fake_create_user)
    monkeypatch.setattr(app_module, "migrate_guest_trips", lambda gid, uid: 2 if gid else 0)

    # First anonymous call issues signed guest cookie
    me_guest = client.get("/api/auth/me")
    assert me_guest.status_code == 200
    assert me_guest.json()["authenticated"] is False
    assert me_guest.json()["owner_id"].startswith("guest_")

    # Register migrates guest trips and sets HttpOnly JWT cookie
    reg = client.post(
        "/api/auth/register",
        json={
            "name": "Alex Rivera",
            "email": "alex@example.com",
            "password": "Password123!",
        },
    )
    assert reg.status_code == 201
    assert reg.json()["success"] is True
    assert reg.json()["migrated_trips"] == 2

    me_authed = client.get("/api/auth/me")
    assert me_authed.json()["authenticated"] is True
    assert me_authed.json()["user"]["email"] == "alex@example.com"

    # Cross-user thread hijack attempt returns 403
    monkeypatch.setattr(app_module, "is_thread_owned_by_other", lambda tid, oid: True)
    hijack = client.post(
        "/api/travel",
        json={"message": "Steal thread", "thread_id": "other_users_thread"},
    )
    assert hijack.status_code == 403

    # Logout clears auth cookie
    out = client.post("/api/auth/logout")
    assert out.status_code == 200
    assert client.get("/api/auth/me").json()["authenticated"] is False

    # Login succeeds with right password and fails with wrong password
    bad_login = client.post(
        "/api/auth/login",
        json={"email": "alex@example.com", "password": "wrong"},
    )
    assert bad_login.status_code == 401

    ok_login = client.post(
        "/api/auth/login",
        json={"email": "alex@example.com", "password": "Password123!"},
    )
    assert ok_login.status_code == 200
    assert ok_login.json()["user"]["name"] == "Alex Rivera"

    # Profile update: name, email, and password
    def fake_get_by_id(user_id: str, include_password: bool = False):
        for u in users_db.values():
            if u["id"] == user_id:
                return u if include_password else {k: v for k, v in u.items() if k != "password_hash"}
        return None

    def fake_update_profile(user_id: str, *, name=None, email=None, password_hash=None):
        for key, u in list(users_db.items()):
            if u["id"] == user_id:
                if name is not None:
                    u["name"] = name
                if email is not None:
                    del users_db[key]
                    u["email"] = email
                    users_db[email] = u
                if password_hash is not None:
                    u["password_hash"] = password_hash
                return {k: v for k, v in u.items() if k != "password_hash"}
        return None

    monkeypatch.setattr(app_module, "get_user_by_id", fake_get_by_id)
    monkeypatch.setattr(app_module, "update_user_profile", fake_update_profile)

    bad_pw = client.patch(
        "/api/auth/me",
        json={"name": "Alex M.", "current_password": "wrong", "new_password": "NewPassword456!"},
    )
    assert bad_pw.status_code == 401

    updated = client.patch(
        "/api/auth/me",
        json={
            "name": "Alex Morgan",
            "email": "alex.morgan@example.com",
            "current_password": "Password123!",
            "new_password": "NewPassword456!",
        },
    )
    assert updated.status_code == 200
    assert updated.json()["user"]["name"] == "Alex Morgan"
    assert updated.json()["user"]["email"] == "alex.morgan@example.com"

    # Refreshed JWT cookie reflects new details immediately
    me_after = client.get("/api/auth/me")
    assert me_after.json()["user"]["name"] == "Alex Morgan"
    assert me_after.json()["user"]["email"] == "alex.morgan@example.com"
