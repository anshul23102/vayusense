"""A live reading too thin for an index is still shown, apart from the index."""
from fastapi.testclient import TestClient

from app import live
from app.main import app

client = TestClient(app)
AT = "2026-12-24T15:30:00+00:00"


def reading(*params):
    return {"concs": {p: {"value": 209.0, "unit": "µg/m³"} for p in params},
            "last_updated": AT, "stations": 1}


def aqi(monkeypatch, value):
    monkeypatch.setattr(live, "get_live_city", lambda city: value)
    return client.get("/api/aqi?city=Delhi").json()


def test_a_thin_live_reading_comes_beside_the_archive_index(monkeypatch):
    archive_only = aqi(monkeypatch, None)
    got = aqi(monkeypatch, reading("pm25"))
    assert got["source"] == "archive" and got["aqi"] == archive_only["aqi"]
    assert got["live_partial"] == {
        "readings": [{"parameter": "pm25", "value": 209.0, "unit": "µg/m³"}],
        "oldest_reading_at": AT, "stations": 1}


def test_nothing_extra_without_a_live_reading_or_with_a_live_index(monkeypatch):
    assert aqi(monkeypatch, None)["live_partial"] is None
    full = aqi(monkeypatch, reading("pm25", "no2", "o3"))
    assert full["source"] == "live" and full["live_partial"] is None


def test_city_page_has_a_line_for_it():
    text = client.get("/city/delhi").text
    assert 'id="livePartial"' in text and "not part of the index" in text
