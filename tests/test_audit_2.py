"""Faults found by using the site and the chat, 26 December 2026."""
import asyncio
import json
import re
from pathlib import Path

import pandas as pd
import pytest
from fastapi.testclient import TestClient

from agents import agent, more_tools, tools
from app import chat, cpcb_feed, live, main

TEMPLATES = Path(__file__).resolve().parent.parent / "app" / "templates"


@pytest.fixture
def client(monkeypatch):
    for module, name in ((cpcb_feed, "get_city"), (live, "get_live_city"), (live, "peek_live_city")):
        monkeypatch.setattr(module, name, lambda *a, **k: None)
    return TestClient(main.app)


def test_the_snapshot_rounds_a_level_only_once(monkeypatch):
    # 214.46 is 214 on the index table; rounding to 214.5 first made it 215 and the index one higher
    day = pd.Timestamp("2026-12-21")
    rows = [("pm25", 214.46), ("pm10", 100.0), ("no2", 20.0)]
    frame = pd.DataFrame([{"city": "Delhi", "parameter": p, "date": day, "mean": v, "max": v, "count": 1, "roll7": v,
                           "anomaly": False, "zscore": 0.0} for p, v in rows])
    monkeypatch.setattr(tools, "_daily", lambda: frame)
    from agents.aqi import daily_index
    assert json.loads(tools.get_archive_snapshot("Delhi"))["aqi"] == daily_index(frame)["aqi"].iloc[0]


@pytest.mark.parametrize("said, city", [("Bangalore", "Bengaluru"), ("bombay", "Mumbai"), ("New Delhi", "Delhi"),
                                        ("Calcutta", "Kolkata"), ("Madras", "Chennai"), ("Vizag", "Visakhapatnam")])
def test_a_city_answers_to_its_other_names(said, city, client):
    assert tools.city_name(said) == city
    moved = client.get(f"/city/{said.lower()}", follow_redirects=False)
    assert moved.status_code in (301, 307, 308) and moved.headers["location"] == f"/city/{city.lower()}"


def test_the_agents_tools_understand_other_names():
    got = asyncio.run(agent.off_loop(tools.get_worst_stations)(city="Bangalore"))
    assert "error" not in json.loads(got)


def test_the_plain_answer_understands_other_names(client):
    assert "Bengaluru" in chat.plain_answer("Is Bangalore safe?", "Delhi", None)[0]


def test_an_unknown_city_is_not_reported_as_having_no_alerts(client):
    assert client.get("/api/alerts?city=Nowhere").status_code == 404
    assert client.get("/api/alerts?city=Shillong").status_code == 200


def test_link_checkers_may_ask_for_headers_only(client):
    assert [client.head(p).status_code for p in ("/", "/dashboard", "/city/delhi")] == [200, 200, 200]


def test_days_with_only_pm25_are_given_as_pm25():
    got = json.loads(more_tools.get_history("Delhi", "2023-11-01", "2023-11-30"))
    assert "error" not in got and "average_aqi" not in got
    assert got["pm25_only"]["worst_day"]["pm25"] >= got["pm25_only"]["average"] > 100
    assert "PM2.5" in got["say_this"]
    worst = got["pm25_only"]["worst_day"]
    assert worst["times_who_guideline"] == pytest.approx(worst["pm25"] / 15, abs=0.06)


def test_a_period_with_nothing_is_still_an_error():
    assert "error" in json.loads(more_tools.get_history("Delhi", "2031-01-01", "2031-01-05"))


def test_the_pages_say_what_is_true():
    city, landing = (TEMPLATES / "index.html").read_text(), (TEMPLATES / "landing.html").read_text()
    assert "stations within <span" not in city              # Baddi's list has stations in Chandigarh
    assert "${u.stations} government stations" not in city  # "1 government stations"
    assert "not a probability" not in landing               # the ranges are tested to hold 4 times in 5
    for page in TEMPLATES.glob("*.html"):
        assert not re.search("[\U0001F300-\U0001FAFF]", page.read_text()), page.name
        assert "bangalore" in page.read_text(), page.name   # the search box knows the old names


def test_the_advisor_tells_a_greeting_from_thanks():
    text = agent.health_advisor_agent.instruction
    assert "hi, hello or namaste" in text


def test_a_period_without_an_index_draws_no_index_card():
    class Response:
        name, response = "get_history", {"result": more_tools.get_history("Delhi", "2023-11-01", "2023-11-30")}

    class Event:
        def get_function_responses(self):
            return [Response]
    assert chat.extras(Event()) == []
