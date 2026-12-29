"""Faults found in the audit of 29 December 2026."""
import json
import threading
import time
from datetime import date

import pandas as pd
import pytest
from fastapi.testclient import TestClient

from agents import alerts, more_tools, tools
from agents.health_guidance import GUIDANCE, forecast_advice
from app import chat, cpcb_feed, live, main

client = TestClient(main.app)


@pytest.fixture(autouse=True)
def no_live_feed(monkeypatch):
    monkeypatch.setattr(cpcb_feed, "get_city", lambda *a, **k: None)
    monkeypatch.setattr(live, "get_live_city", lambda *a, **k: None)
    monkeypatch.setattr(live, "peek_live_city", lambda *a, **k: None)


def _table(rows):
    return pd.DataFrame([{"city": "Testpur", "parameter": p, "date": pd.Timestamp(d), "mean": v, "roll7": v, "max": v,
                          "count": 24, "anomaly": False, "zscore": 0.0} for p, d, v in rows])


def test_a_pollutant_silent_for_months_does_not_set_the_index(monkeypatch):
    table = _table([("pm25", "2026-12-20", 20.0), ("pm10", "2026-12-20", 40.0), ("no2", "2026-12-18", 10.0),
                    ("so2", "2026-08-23", 900.0)])
    monkeypatch.setattr(tools, "_daily", lambda: table)
    snap = json.loads(tools.get_archive_snapshot("Testpur"))
    assert snap["data_as_of"] == "2026-12-20"
    assert snap["aqi_dominant"] != "so2" and snap["aqi"] <= 50
    assert snap["pollutants"]["so2"]["latest_date"] == "2026-08-23"      # still shown, with its own date
    concs, _, as_of = main._archive_concs("Testpur")
    assert set(concs) == {"pm25", "pm10", "no2"} and as_of == "2026-12-20"


def test_a_dead_sensor_does_not_push_out_the_real_levels():
    day = date(2026, 12, 20)
    assert tools.together({"pm25": (20.0, date(2026, 12, 1)), "co": (0.0, day)}).keys() == {"pm25", "co"}


def test_visitors_who_arrive_together_wait_for_one_answer(monkeypatch):
    runs = []

    def slow():
        runs.append(1)
        time.sleep(.05)
        return [{"city": "Delhi"}]
    monkeypatch.setattr(alerts, "_last", None)
    monkeypatch.setattr(alerts, "_find_alerts", slow)
    kept = tools.once()(slow)
    for ask in (alerts.get_active_alerts, kept):
        runs.clear()
        crowd = [threading.Thread(target=ask) for _ in range(8)]
        [t.start() for t in crowd], [t.join() for t in crowd]
        assert len(runs) == 1


@pytest.mark.parametrize("path", ["trend", "stations", "analysis", "yoy", "forecast_bench", "calendar", "export", "trust",
                                  "forecast", "alerts"])
def test_other_spellings_of_a_city_work_everywhere(path):
    usual, other = (client.get(f"/api/{path}", params={"city": c}) for c in ("Bengaluru", " bangalore "))
    assert usual.status_code == other.status_code == 200
    if path == "export":
        assert usual.text == other.text and usual.headers["content-disposition"] == other.headers["content-disposition"]
    else:
        same = lambda r: {k: v for k, v in r.json().items() if k != "generated_at"} if isinstance(r.json(), dict) else r.json()
        assert same(usual) == same(other)


def test_pollutants_may_be_written_the_usual_way():
    assert [tools.pollutant_code(p) for p in ("PM2.5", "pm 10", "NO\u2082", "Ozone", "carbon monoxide", "pm25")] \
        == ["pm25", "pm10", "no2", "o3", "co", "pm25"]
    for path in ("trend", "forecast", "forecast_bench", "trust"):
        assert client.get(f"/api/{path}", params={"city": "Delhi", "parameter": "PM2.5"}).status_code == 200
        assert client.get(f"/api/{path}", params={"city": "Delhi", "parameter": "lead"}).status_code == 404


def test_carbon_monoxide_is_never_given_in_micrograms():
    for tool in (tools.get_forecast, tools.get_trend, tools.get_forecast_bench):
        got = json.loads(tool("Delhi", "co"))
        assert got["unit"] == "mg/m\u00b3", tool.__name__
        assert "ug/m3" not in json.dumps(got) and "\\u00b5g" not in json.dumps(got)
    assert json.loads(tools.get_trend("Delhi", "pm25"))["unit"] == "\u00b5g/m\u00b3"


def test_an_old_archive_is_not_reported_as_clean_air():
    got = client.get("/api/alerts?city=Imphal").json()
    assert got["count"] == 0 and got["data_too_old"] is True and got["data_as_of"].startswith("2025")


def test_the_answer_names_the_hours_it_looked_at(monkeypatch):
    asked = []

    def hourly(city, hours):
        asked.append(hours)
        return json.dumps({f"rain_in_the_next_{hours}_hours": {"verdict": "rain unlikely", "highest_hourly_chance_pct": 5,
                                                               "total_mm": 0, "wettest_hour": None}, "hours": []})
    monkeypatch.setattr(chat, "get_hourly_weather", hourly)
    text, _ = chat._plain_weather("Delhi", "will it rain in the next 48 hours")
    assert asked == [24] and "next 24 hours" in text and "48" not in text


def test_tomorrows_advice_is_as_strict_without_the_ai_as_on_the_page(monkeypatch):
    # 90 is only Satisfactory in India's index, but as PM2.5 it is several times WHO's guideline
    day = {"date": "2026-12-30", "days_from_today": 1, "aqi": 90, "category": "Satisfactory", "main_pollutant": "pm25",
           "aqi_low": 70, "aqi_high": 110}
    monkeypatch.setattr(tools, "get_outlook", lambda *a: json.dumps({"city": "Delhi", "outlook": [day]}))
    level = main._air_for_advice("Delhi")["tomorrow"]["advice"]["key"]
    assert level == forecast_advice(day)["key"] != "satisfactory"
    text, _ = chat.plain_answer("is it safe tomorrow in Delhi", "Delhi", None)
    assert GUIDANCE["general"][level]["dos"][0] in text


def test_the_pages_make_no_claim_the_site_cannot_keep():
    pages = {p: client.get(p).text for p in ("/", "/dashboard", "/city/delhi")}
    for path, html in pages.items():
        for claim in ("cuDF", "RAPIDS", "any day since 2018", "within normal bounds", "OpenAQ monitoring",
                      "same calendar week last year, across all 36", "Every archived day, for every", "same honest basis"):
            assert claim not in html, (path, claim)
    assert 'aria-label="Search for a city"' in pages["/"]
