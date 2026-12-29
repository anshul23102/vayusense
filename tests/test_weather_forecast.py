"""The hours and days ahead: each hour's rain belongs to the hour it falls in."""
from datetime import datetime, timedelta

import pandas as pd
import pytest
from fastapi.testclient import TestClient

import app.weather as weather
from app.main import app
from vayucast import weather as cast_weather

NOW = datetime(2026, 7, 10, 14, 40)


def payload(days=8, rain=None, chance=None, code=None, temp=30.0):
    """`rain`, `chance` and `code` are given by Open-Meteo's own stamps: the end of the hour."""
    times = [datetime(2026, 7, 10) + timedelta(hours=i) for i in range(24 * days)]
    pick = lambda given, default: [(given or {}).get(t, default) for t in times]
    n = len(times)
    return {"current": {"temperature_2m": 31, "time": "2026-07-10T14:30"},
            "daily": {"time": ["2026-07-10"], "sunrise": ["2026-07-10T05:32"], "sunset": ["2026-07-10T19:21"]},
            "hourly": {"time": [t.isoformat(timespec="minutes") for t in times],
                       "temperature_2m": [temp] * n, "apparent_temperature": [temp + 2] * n,
                       "relative_humidity_2m": [60] * n, "wind_speed_10m": [8] * n, "wind_direction_10m": [90] * n,
                       "wind_gusts_10m": [15] * n, "uv_index": [3] * n, "precipitation": pick(rain, 0.0),
                       "precipitation_probability": pick(chance, 5), "weather_code": pick(code, 0)}}


@pytest.fixture
def at_1440(monkeypatch, tmp_path):
    weather._raw.clear()
    monkeypatch.setattr(weather, "_clock_now", lambda: NOW)
    monkeypatch.setattr(weather, "STORED_HOURS", tmp_path / "none.parquet")
    weather._stored_hours.cache_clear()
    yield monkeypatch
    weather._raw.clear()
    weather._stored_hours.cache_clear()


def serve(monkeypatch, data):
    monkeypatch.setattr(weather, "_request", lambda *a: data)


def test_rain_stamped_16_00_falls_in_the_hour_from_15_00(at_1440):
    four = datetime(2026, 7, 10, 16)
    serve(at_1440, payload(rain={four: 3.2}, chance={four: 90}, code={four: 63}))
    hours = {h["time"][11:]: h for h in weather.get_forecast("Delhi")["hours"][:24]}
    assert (hours["15:00"]["rain_mm"], hours["15:00"]["rain_chance_pct"], hours["15:00"]["sky"]) == (3.2, 90, "rain")
    assert hours["16:00"]["rain_mm"] == 0 and hours["16:00"]["kind"] == "clear"


def test_seven_full_days_start_with_today(at_1440):
    serve(at_1440, payload())
    out = weather.get_forecast("Delhi")
    assert [d["date"] for d in out["days"]] == [f"2026-07-{d}" for d in range(10, 17)]
    assert len(out["hours"]) == 7 * 24 and out["source"] == "live"
    assert out["days"][0]["sunrise"] == "05:32"


def test_the_day_is_named_by_what_matters(at_1440):
    wet = {datetime(2026, 7, 10, h): 4.0 for h in (17, 18)}
    trace = {datetime(2026, 7, 11, 17): 0.2}
    fog = {datetime(2026, 7, 12, h): 45 for h in range(5, 10)}
    serve(at_1440, payload(rain=wet | trace, code={t: 65 for t in wet} | {t: 51 for t in trace} | fog))
    days = weather.get_forecast("Delhi")["days"]
    assert [d["kind"] for d in days[:4]] == ["rain", "clear", "fog", "clear"]
    assert days[0]["rain_hours"] == ["16:00", "17:00"] and days[0]["rain_mm"] == 8


@pytest.mark.parametrize("temp, feel", [(40.0, "hot"), (8.0, "cold"), (25.0, "mild")])
def test_hot_and_cold_days(at_1440, temp, feel):
    serve(at_1440, payload(temp=temp))
    assert weather.get_forecast("Delhi")["days"][0]["feel"] == feel


def test_now_and_forecast_share_one_request(at_1440):
    calls = []
    at_1440.setattr(weather, "_request", lambda *a: calls.append(1) or payload())
    weather._cache.clear()
    weather.get_weather("Delhi"), weather.get_forecast("Delhi")
    assert len(calls) == 1
    weather._cache.clear()


def store(tmp_path, monkeypatch, issued):
    path = tmp_path / "weather_hours.parquet"
    cast_weather.write_hours({"Delhi": payload()}, path, now=pd.Timestamp(issued))
    monkeypatch.setattr(weather, "STORED_HOURS", path)
    weather._stored_hours.cache_clear()
    serve(monkeypatch, None)


def test_the_stored_hours_stand_in_and_say_when_they_were_issued(at_1440, tmp_path):
    store(tmp_path, at_1440, "2026-07-10 02:00")
    out = weather.get_forecast("Delhi")
    assert out["source"] == "stored" and out["issued_at"] == "2026-07-10T02:00" and len(out["days"]) == 7


def test_stored_hours_that_are_too_old_are_not_used(at_1440, tmp_path):
    store(tmp_path, at_1440, "2026-07-06 02:00")
    assert weather.get_forecast("Delhi") is None


def test_rain_over_a_stretch():
    hour = lambda t, mm, pct: {"time": t, "rain_mm": mm, "rain_chance_pct": pct}
    dry = weather.rain_over([hour("a", 0.0, 3), hour("b", 0.0, 8)])
    assert dry["verdict"] == "rain is unlikely" and dry["wettest_hour"] is None
    wet = weather.rain_over([hour("a", 0.4, 40), hour("b", 2.0, 75)])
    assert (wet["verdict"], wet["highest_hourly_chance_pct"], wet["total_mm"], wet["wettest_hour"]) == (
        "rain is likely", 75, 2.4, "b")


def test_the_route(at_1440):
    serve(at_1440, payload())
    client = TestClient(app)
    assert client.get("/api/weather/forecast?city=New Delhi").json()["city"] == "Delhi"
    assert client.get("/api/weather/forecast?city=Atlantis").status_code == 404
