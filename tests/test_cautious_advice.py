"""CPCB's bands are lenient, so the health advice also looks at how many times
over WHO's 24-hour guideline each pollutant is, and takes the stricter of the two."""
import json
from pathlib import Path

import pytest

import agents.tools as tools
from agents import agent
from agents.aqi import ARCHIVE_UNITS
from agents.health_guidance import advice_level
from app import live
from app.main import _city_aqi


@pytest.mark.parametrize("pm25,key", [
    (15, "good"), (20, "satisfactory"), (31, "moderate"),
    (60, "poor"), (130, "very_poor"), (230, "severe"),
])
def test_who_multiples_set_how_careful_the_advice_is(pm25, key):
    assert advice_level("good", {"pm25": pm25}, ARCHIVE_UNITS)["key"] == key


def test_the_reason_names_the_pollutant_furthest_over_its_guideline():
    out = advice_level("satisfactory", {"pm25": 60, "pm10": 50}, ARCHIVE_UNITS)
    assert out["label"] == "Poor"
    assert out["raised_by"] == {"pollutant": "pm25", "times_who": 4.0}


def test_advice_is_never_milder_than_the_index_category():
    out = advice_level("very_poor", {"pm25": 20}, ARCHIVE_UNITS)
    assert out["key"] == "very_poor" and out["raised_by"] is None


def test_gas_units_are_converted_before_comparing():
    # 26.7 ppb NO2 is about 50 ug/m3, twice WHO's 25
    out = advice_level("good", {"no2": 27}, {"no2": "ppb"})
    assert out["raised_by"]["times_who"] == 2.0


def test_the_aqi_endpoint_carries_the_advice_level(monkeypatch):
    monkeypatch.setattr(live, "get_live_city", lambda c: {
        "concs": {p: {"value": v, "unit": "µg/m³"} for p, v in
                  {"pm25": 60.0, "pm10": 90.0, "no2": 20.0}.items()},
        "last_updated": "2026-12-24T04:00:00+00:00", "stations": 2})
    out = _city_aqi("Delhi", allow_fetch=True)
    assert out["category"]["key"] == "satisfactory"
    assert out["advice"]["key"] == "poor"


def test_chat_advice_takes_the_worse_of_daily_means_and_live_readings(monkeypatch):
    monkeypatch.setattr(live, "get_live_city", lambda c: {
        "concs": {"pm25": {"value": 400.0, "unit": "µg/m³"}},
        "last_updated": "2026-12-24T04:00:00+00:00", "stations": 1})
    snap = json.loads(tools.get_city_snapshot("Delhi"))
    assert snap["advice_level"]["key"] == "severe"
    assert snap["advice_level"]["based_on"] == "live readings"


def test_both_agents_are_told_to_use_the_advice_level():
    assert "advice_level" in agent.data_analyst_agent.instruction
    assert "advice_level" in agent.health_advisor_agent.instruction


def test_the_page_picks_guidance_by_advice_level_and_says_why():
    server = Path("app/main.py").read_text()
    assert 'personal_advice.advise(who, doing, then["advice"]["key"]' in server
    assert "times WHO" in Path("app/static/advice.js").read_text()
