"""When Open-Meteo refuses the server, the day's stored forecast stands in, and says so."""
from datetime import date

import pandas as pd

import app.weather as weather
from vayucast import weather as cast_weather


def _stored(tmp_path, monkeypatch, day="2026-12-25"):
    path = tmp_path / "w.parquet"
    pd.DataFrame([{"city": "Delhi", "date": pd.Timestamp(day), "temp": 18.73, "rh": 83.2,
                   "wind": 7.5, "wind_u": 0.0, "wind_v": 5.0}]).to_parquet(path)
    monkeypatch.setattr(weather, "STORED", path)
    monkeypatch.setattr(weather, "_today", lambda: date(2026, 12, 25))
    weather._stored_table.cache_clear()
    weather._cache.clear()


def test_the_stored_forecast_is_served_when_the_live_call_fails(tmp_path, monkeypatch):
    _stored(tmp_path, monkeypatch)
    monkeypatch.setattr(weather, "_fetch", lambda c: None)
    out = weather.get_weather("Delhi")
    assert (out["temp_c"], out["humidity_pct"], out["wind_kmh"]) == (18.7, 83.2, 7.5)
    assert out["uv_index"] is None and out["source"] == "forecast"
    assert out["wind_deg"] == 180   # blowing north, so coming from the south


def test_live_weather_is_preferred(tmp_path, monkeypatch):
    _stored(tmp_path, monkeypatch)
    monkeypatch.setattr(weather, "_fetch", lambda c: {"temp_c": 30, "source": "live"})
    assert weather.get_weather("Delhi")["temp_c"] == 30


def test_an_old_forecast_is_not_passed_off_as_today(tmp_path, monkeypatch):
    _stored(tmp_path, monkeypatch, day="2026-12-20")
    monkeypatch.setattr(weather, "_fetch", lambda c: None)
    assert weather.get_weather("Delhi") is None


def test_the_refresh_writes_the_table(tmp_path):
    hours = pd.date_range("2026-12-25", periods=48, freq="h")
    payload = {"hourly": {"time": hours.astype(str).tolist(),
                          **{v: [10.0] * 48 for v in cast_weather.VARIABLES}}}
    out = tmp_path / "weather_days.parquet"
    cast_weather.fetch_latest(store=tmp_path, get=lambda u, p: payload, log=lambda m: None, days_file=out)
    table = pd.read_parquet(out)
    assert table["city"].nunique() == 36 and len(table) == 72
