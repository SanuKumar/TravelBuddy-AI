from unittest.mock import MagicMock

import pytest

import backend


def test_get_database_url_skips_ssl_for_local_hosts(monkeypatch):
    monkeypatch.setenv("DATABASE_URL", "postgresql://user:pass@localhost:5432/travel")
    assert backend.get_database_url() == "postgresql://user:pass@localhost:5432/travel"

    monkeypatch.setenv("DATABASE_URL", "postgresql://user:pass@postgres:5432/travel")
    assert backend.get_database_url() == "postgresql://user:pass@postgres:5432/travel"


def test_get_database_url_adds_ssl_for_remote_hosts(monkeypatch):
    monkeypatch.setenv(
        "DATABASE_URL",
        "postgresql://user:pass@dpg-example.oregon-postgres.render.com/travel",
    )
    assert (
        backend.get_database_url()
        == "postgresql://user:pass@dpg-example.oregon-postgres.render.com/travel?sslmode=require"
    )


def test_get_database_url_missing_raises(monkeypatch):
    monkeypatch.delenv("DATABASE_URL", raising=False)
    with pytest.raises(ValueError, match="DATABASE_URL is missing"):
        backend.get_database_url()


def test_intent_classification_and_conditional_routing():
    # First turn always runs full parallel plan
    assert backend.classify_intent("Make Day 2 cheaper", has_existing_plan=False) == "full_plan"
    assert backend.route_after_router({"intent": "full_plan"}) == [
        "flight_agent",
        "hotel_agent",
    ]

    # Follow-up itinerary refinement skips flight & hotel API calls
    assert (
        backend.classify_intent("Make Day 2 more budget friendly", has_existing_plan=True)
        == "refine_itinerary"
    )
    assert backend.route_after_router({"intent": "refine_itinerary"}) == [
        "itinerary_agent"
    ]

    # Follow-up hotel change routes only to hotel_agent
    assert (
        backend.classify_intent("Suggest quieter boutique hotels", has_existing_plan=True)
        == "update_hotels"
    )
    assert backend.route_after_router({"intent": "update_hotels"}) == ["hotel_agent"]

    # Follow-up flight change routes only to flight_agent
    assert (
        backend.classify_intent("Check flights from Kolkata instead", has_existing_plan=True)
        == "update_flights"
    )
    assert backend.route_after_router({"intent": "update_flights"}) == ["flight_agent"]

    # New trip request resets to full parallel plan
    assert (
        backend.classify_intent("Plan a 5 day trip to Rome", has_existing_plan=True)
        == "full_plan"
    )


def test_parallel_safe_reducers():
    assert backend._merge_counter(3, 1) == 4
    assert backend._merge_counter(4, -1) == 0

    timings = backend._merge_timings({"flight_agent": 0.5}, {"hotel_agent": 0.7})
    assert timings == {"flight_agent": 0.5, "hotel_agent": 0.7}
    assert backend._merge_timings(timings, {"__reset__": True, "router_agent": 0.01}) == {
        "router_agent": 0.01
    }

    tokens = backend._merge_token_usage(
        {"prompt_tokens": 100, "completion_tokens": 50, "total_tokens": 150},
        {"prompt_tokens": 80, "completion_tokens": 40, "total_tokens": 120},
    )
    assert tokens == {"prompt_tokens": 180, "completion_tokens": 90, "total_tokens": 270}
    assert backend._merge_token_usage(tokens, {"__reset__": True}) == {
        "prompt_tokens": 0,
        "completion_tokens": 0,
        "total_tokens": 0,
    }


def test_parse_budget_from_answer_and_title():
    raw = (
        "## Trip Summary\nTokyo adventure!\n\n"
        "```budget-json\n"
        '{"currency": "USD", "target_budget": 1200, "items": ['
        '{"category": "Flights", "amount": 500, "notes": "RT"}, '
        '{"category": "Hotels", "amount": 450, "notes": "3 nights"}'
        "]}\n"
        "```"
    )
    clean_md, budget = backend.parse_budget_from_answer(raw)
    assert "```budget-json" not in clean_md
    assert "Tokyo adventure!" in clean_md
    assert budget is not None
    assert budget["currency"] == "USD"
    assert budget["total_estimated"] == 950.0
    assert budget["target_budget"] == 1200.0
    assert len(budget["items"]) == 2

    assert (
        backend.derive_trip_title("Plan a 5 days Dubai trip from Dhaka")
        == "5 days Dubai trip from Dhaka"
    )


def test_extract_trip_from_legacy_checkpoint_state():
    from langchain_core.messages import AIMessage, HumanMessage

    legacy_values = {
        "user_query": "Plan a 5 day Dubai trip from Dhaka",
        "flight_results": "Live flights DAC -> DXB",
        "hotel_results": "1. **Rove Downtown**\n  https://rovehotels.com\n Central budget hotel with pool.",
        "itinerary": "Day 1: Burj Khalifa",
        "messages": [
            HumanMessage(content="Plan a 5 day Dubai trip from Dhaka"),
            AIMessage(content="Flight results fetched."),
            AIMessage(content="Hotel information fetched."),
            AIMessage(content="# Trip Summary\n5 Days in Dubai"),
        ],
        "llm_calls": 4,
    }

    extracted = backend._extract_trip_from_checkpoint_state(
        "user_legacy_1", legacy_values
    )
    assert extracted is not None
    payload, query_text = extracted
    assert query_text == "Plan a 5 day Dubai trip from Dhaka"
    assert payload["thread_id"] == "user_legacy_1"
    assert "5 Days in Dubai" in payload["answer"]
    assert len(payload["hotel_items"]) == 1
    assert payload["hotel_items"][0]["name"] == "Rove Downtown"


def test_compiled_graph_parallel_and_multiturn_routing(monkeypatch):
    from langgraph.checkpoint.memory import MemorySaver

    flight_mock = MagicMock(return_value="Flight NH840 DAC->NRT")
    hotel_mock = MagicMock(return_value="Hotel Gracery Shinjuku")
    monkeypatch.setattr(backend, "search_flights", flight_mock)
    monkeypatch.setattr(backend, "tavily_search", hotel_mock)

    llm_response_1 = MagicMock(
        content="Day 1: Tokyo Tower",
        usage_metadata={"input_tokens": 100, "output_tokens": 50, "total_tokens": 150},
    )
    llm_response_2 = MagicMock(
        content="# Trip Summary\nInitial Tokyo Plan",
        usage_metadata={"input_tokens": 120, "output_tokens": 80, "total_tokens": 200},
    )
    llm_response_3 = MagicMock(
        content="Day 1: Budget Tokyo Tower & Senso-ji",
        usage_metadata={"input_tokens": 110, "output_tokens": 60, "total_tokens": 170},
    )
    llm_response_4 = MagicMock(
        content="# Trip Summary\nBudget Tokyo Plan",
        usage_metadata={"input_tokens": 130, "output_tokens": 90, "total_tokens": 220},
    )

    fake_llm = MagicMock()
    fake_llm.invoke.side_effect = [
        llm_response_1,
        llm_response_2,
        llm_response_3,
        llm_response_4,
    ]
    monkeypatch.setattr(backend, "get_llm", lambda: fake_llm)

    compiled = backend.build_travel_graph().compile(checkpointer=MemorySaver())
    monkeypatch.setattr(backend, "init_travel_graph", lambda: compiled)

    # Turn 1: Full parallel plan (runs flight + hotel + itinerary + final = 4 steps)
    turn1 = backend.run_travel_agent("Plan a 3 day Tokyo trip", thread_id="thread-multi")
    assert turn1["intent"] == "full_plan"
    assert turn1["llm_calls"] == 4
    assert turn1["token_usage"]["total_tokens"] == 350
    assert flight_mock.call_count == 1
    assert hotel_mock.call_count == 1
    assert "Initial Tokyo Plan" in turn1["answer"]

    # Turn 2: Follow-up itinerary refinement (skips flight & hotel -> only 2 steps!)
    turn2 = backend.run_travel_agent("Make Day 1 cheaper", thread_id="thread-multi")
    assert turn2["intent"] == "refine_itinerary"
    assert turn2["llm_calls"] == 2
    assert turn2["token_usage"]["total_tokens"] == 390
    assert flight_mock.call_count == 1  # Not called again!
    assert hotel_mock.call_count == 1  # Not called again!
    assert turn2["flight_results"] == "Flight NH840 DAC->NRT"
    assert turn2["hotel_results"] == "Hotel Gracery Shinjuku"
    assert "Budget Tokyo Plan" in turn2["answer"]
