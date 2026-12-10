from unittest.mock import MagicMock

import pytest

from tools import flight_tool
from tools.cache import TTLCache


@pytest.fixture(autouse=True)
def isolated_cache(monkeypatch):
    cache = TTLCache(redis_url="")
    monkeypatch.setattr(flight_tool, "get_cache", lambda: cache)
    return cache


def test_resolve_location_to_iata():
    assert flight_tool.resolve_location_to_iata("DAC") == "DAC"
    assert flight_tool.resolve_location_to_iata("Tokyo") == "NRT"
    assert flight_tool.resolve_location_to_iata("Bangladesh") == "DAC"
    assert flight_tool.resolve_location_to_iata("Dubai") == "DXB"


def test_parse_route_patterns():
    assert flight_tool.parse_route("Give me all country flight info") == (None, None)
    assert flight_tool.parse_route("Flights from DAC to NRT") == ("DAC", "NRT")
    assert flight_tool.parse_route("Plan a 5 days Dubai trip from Dhaka") == ("DAC", "DXB")
    assert flight_tool.parse_route("Plan a trip from India to Paris") == ("DEL", "CDG")


def test_search_flights_missing_key(monkeypatch):
    monkeypatch.setattr(flight_tool, "API_KEY", None)
    monkeypatch.delenv("AVIATIONSTACK_API_KEY", raising=False)

    result = flight_tool.search_flights("Flights from DAC to NRT")
    assert "AVIATIONSTACK_API_KEY is missing" in result


def test_search_flights_success_and_caches_result(monkeypatch):
    monkeypatch.setattr(flight_tool, "API_KEY", "test-key")

    mock_response = MagicMock()
    mock_response.status_code = 200
    mock_response.json.return_value = {
        "data": [
            {
                "airline": {"name": "ANA"},
                "flight": {"iata": "NH840"},
                "flight_status": "scheduled",
                "departure": {
                    "airport": "Hazrat Shahjalal",
                    "iata": "DAC",
                    "terminal": "2",
                    "gate": "A4",
                    "scheduled": "2026-12-20T10:00:00+06:00",
                    "delay": 0,
                },
                "arrival": {
                    "airport": "Narita International",
                    "iata": "NRT",
                    "terminal": "1",
                    "gate": "B2",
                    "scheduled": "2026-12-20T19:30:00+09:00",
                    "delay": None,
                },
            }
        ]
    }
    mock_get = MagicMock(return_value=mock_response)
    monkeypatch.setattr(flight_tool.requests, "get", mock_get)

    first = flight_tool.search_flights("Flights from DAC to NRT")
    second = flight_tool.search_flights("Flights from DAC to NRT")

    assert "Live flights from DAC to NRT" in first
    assert "ANA" in first
    assert "NH840" in first
    assert first == second
    assert mock_get.call_count == 1


def test_search_flights_api_error(monkeypatch):
    monkeypatch.setattr(flight_tool, "API_KEY", "test-key")

    mock_response = MagicMock()
    mock_response.status_code = 200
    mock_response.json.return_value = {
        "error": {"code": "usage_limit_reached", "message": "Monthly quota exceeded"}
    }
    monkeypatch.setattr(flight_tool.requests, "get", MagicMock(return_value=mock_response))

    result = flight_tool.search_flights("Flights from DAC to DXB")
    assert "usage_limit_reached" in result
    assert "Monthly quota exceeded" in result
