"""What the page and the chat say about how far a number can be trusted."""
import json
from datetime import date

import pytest
from fastapi.testclient import TestClient

from agents import agent, tools
from app import live
from app.main import app

client = TestClient(app)

LIVE = {"concs": {"pm25": {"value": 301.0, "unit": "µg/m³"},
                  "pm10": {"value": 380.0, "unit": "µg/m³"},
                  "no2": {"value": 60.0, "unit": "µg/m³"}},
        "last_updated": "2026-12-24T09:30:00+00:00", "stations": 3}


@pytest.fixture
def live_reading(monkeypatch):
    monkeypatch.setattr(live, "get_live_city", lambda city: LIVE)
    monkeypatch.setattr(live, "peek_live_city", lambda city: LIVE)


def test_every_level_says_how_old_it_is_and_how_many_stations_back_it():
    body = client.get("/api/trust?city=Delhi").json()
    pm25 = next(r for r in body["levels"] if r["parameter"] == "pm25")
    assert pm25["age_days"] == (tools._today() - date.fromisoformat(pm25["date"])).days
    assert pm25["trust"] in "ABC"
    assert 0 < pm25["stations"] <= pm25["stations_available"]
    assert body["live"] is None


def test_the_forecast_comes_with_its_range_meaning_and_past_error():
    forecast = client.get("/api/trust?city=Delhi&parameter=pm25").json()["forecast"]
    assert forecast["typical_error"] > 0
    assert forecast["range_note"] and forecast["method"]


def test_trust_for_an_unknown_city_is_404():
    assert client.get("/api/trust?city=Atlantis").status_code == 404


def test_a_live_index_says_it_rests_on_single_readings(live_reading):
    body = client.get("/api/aqi?city=Delhi").json()
    assert body["stations"] == 3
    assert "single latest readings" in body["basis"] and "3 stations" in body["basis"]


def test_chat_sees_the_live_readings_beside_the_daily_means(live_reading):
    snap = json.loads(tools.get_city_snapshot("Delhi"))
    assert snap["live"]["latest_readings"] == {"pm25": 301.0, "pm10": 380.0, "no2": 60.0}
    assert snap["live"]["stations"] == 3
    assert snap["pollutants"]["pm25"]["daily_mean"] != 301.0


def test_the_page_overlay_is_unchanged_by_the_chat_live_block(live_reading):
    snap = client.get("/api/snapshot?city=Delhi").json()
    assert snap["pollutants"]["pm25"]["daily_mean"] == 301.0
    assert "live" not in snap


def test_both_agents_are_told_that_live_readings_come_before_the_stale_archive():
    for prompt in (agent.data_analyst_agent.instruction, agent.health_advisor_agent.instruction):
        assert '"live" block' in prompt
        assert "without a \"live\" block" in prompt


def test_readings_too_thin_for_an_index_are_not_called_the_headline(monkeypatch):
    thin = {"concs": {"pm25": {"value": 40.0, "unit": "µg/m³"}},
            "last_updated": "2026-12-24T09:30:00+00:00", "stations": 1}
    monkeypatch.setattr(live, "get_live_city", lambda city: thin)
    assert client.get("/api/trust?city=Delhi").json()["live"] is None
