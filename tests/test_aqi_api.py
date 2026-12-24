import json

import agents.tools as tools
from app.main import _city_aqi


def test_city_aqi_archive_fallback(monkeypatch):
    import app.live as live
    monkeypatch.setattr(live, "get_live_city", lambda c: None)
    out = _city_aqi("Delhi", allow_fetch=True)
    assert out["source"] == "archive"
    assert out["basis"] == "CPCB National AQI method applied to daily averages"
    assert isinstance(out["aqi"], int) and out["aqi"] > 0
    assert out["category"]["key"] in {"good", "satisfactory", "moderate", "poor", "very_poor", "severe"}
    assert out["dominant"] in out["sub_aqi"]


def test_city_aqi_live_path(monkeypatch):
    import app.live as live
    monkeypatch.setattr(live, "get_live_city",
                        lambda c: {"concs": {"pm25": {"value": 45.0, "unit": "µg/m³"},
                                             "pm10": {"value": 60.0, "unit": "µg/m³"},
                                             "no2": {"value": 20.0, "unit": "µg/m³"}},
                                   "last_updated": "2026-07-20T04:00:00+00:00",
                                   "stations": 3})
    out = _city_aqi("Delhi", allow_fetch=True)
    assert out["source"] == "live"
    assert out["aqi"] == 75  # CPCB: pm25 45 ug/m3
    assert out["last_updated"] == "2026-07-20T04:00:00+00:00"


def test_snapshot_includes_aqi():
    out = json.loads(tools.get_city_snapshot("Delhi"))
    assert isinstance(out["aqi"], int)
    assert out["aqi_category"] in {"Good", "Satisfactory", "Moderately polluted", "Poor", "Very poor", "Severe"}
    assert out["aqi_dominant"] in out["pollutants"]
    assert out["aqi_basis"] == "CPCB National AQI method applied to daily averages"


def test_live_readings_too_thin_for_an_index_fall_back_to_the_archive(monkeypatch):
    import app.live as live
    monkeypatch.setattr(live, "get_live_city",
                        lambda c: {"concs": {"pm25": {"value": 45.0, "unit": "µg/m³"}},
                                   "last_updated": "2026-12-24T04:00:00+00:00", "stations": 1})
    out = _city_aqi("Delhi", allow_fetch=True)
    assert out["source"] == "archive"
