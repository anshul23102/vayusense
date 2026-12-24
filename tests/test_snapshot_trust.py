"""The snapshot says how far each city value can be trusted."""
import json

import pandas as pd

from agents import tools


def _daily(**extra):
    rows = {"city": "Delhi", "parameter": "pm25", "date": pd.date_range("2026-01-01", periods=10),
            "mean": 50.0, "max": 60.0, "count": 72, "roll7": 50.0, "mu": 50.0, "sigma": 1.0,
            "zscore": 0.0, "anomaly": False}
    return pd.DataFrame({**rows, **extra})


def test_snapshot_carries_the_grade_and_station_count(monkeypatch):
    monkeypatch.setattr(tools, "_daily", lambda: _daily(trust="A", n_stations=12, n_available=14))
    got = json.loads(tools.get_city_snapshot("Delhi"))["pollutants"]["pm25"]
    assert (got["trust"], got["stations"], got["stations_available"]) == ("A", 12, 14)


def test_data_without_trust_columns_still_works(monkeypatch):
    monkeypatch.setattr(tools, "_daily", _daily)
    got = json.loads(tools.get_city_snapshot("Delhi"))["pollutants"]["pm25"]
    assert "trust" not in got and got["daily_mean"] == 50.0


def test_a_live_value_does_not_carry_the_archive_trust_grade(monkeypatch):
    from app import main
    snap = {"pollutants": {
        "pm25": {"daily_mean": 50.0, "trust": "A", "stations": 9, "stations_available": 9},
        "o3": {"daily_mean": 20.0, "trust": "B", "stations": 4, "stations_available": 9}}}
    monkeypatch.setattr(main.data_tools, "get_city_snapshot", lambda city: json.dumps(snap))
    monkeypatch.setattr(main.live, "get_live_city",
                        lambda city: {"concs": {"pm25": {"value": 80.0, "unit": "µg/m³"}}})
    monkeypatch.setattr(main, "_city_aqi", lambda city, **kw: {"source": "live", "provider": "openaq"})
    out = main.snapshot("Delhi")["pollutants"]
    assert not {"trust", "stations", "stations_available"} & set(out["pm25"])
    assert out["o3"]["trust"] == "B"
