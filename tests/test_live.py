import json
from datetime import datetime, timedelta, timezone

import app.live as live


def _payload(param="pm25", value=52.0, unit="µg/m³", hours_ago=1, sensor_id="901"):
    ts = (datetime.now(timezone.utc) - timedelta(hours=hours_ago)).isoformat()
    return {"results": [{"sensorsId": int(sensor_id), "value": value,
                         "datetime": {"utc": ts}}]}


def _fake_locations():
    return {"Testville": [{"location_id": 7,
                           "sensors": {"901": {"parameter": "pm25", "unit": "µg/m³"}}}]}


def test_fetch_aggregates_and_caches(monkeypatch):
    live._cache.clear()
    monkeypatch.setattr(live, "_locations", _fake_locations)
    monkeypatch.setattr(live, "_api_key", lambda: "k")
    calls = {"n": 0}

    def fake_get(url):
        calls["n"] += 1
        return _payload()
    monkeypatch.setattr(live, "_get_json", fake_get)

    out = live.get_live_city("Testville")
    assert out["concs"]["pm25"]["value"] == 52.0
    assert out["concs"]["pm25"]["unit"] == "µg/m³"
    assert out["stations"] == 1
    live.get_live_city("Testville")           # second call
    assert calls["n"] == 1                     # served from cache


def test_stale_measurements_mean_no_live(monkeypatch):
    live._cache.clear()
    monkeypatch.setattr(live, "_locations", _fake_locations)
    monkeypatch.setattr(live, "_api_key", lambda: "k")
    monkeypatch.setattr(live, "_get_json", lambda url: _payload(hours_ago=48))
    assert live.get_live_city("Testville") is None


def test_http_failure_returns_none_and_is_cached(monkeypatch):
    live._cache.clear()
    monkeypatch.setattr(live, "_locations", _fake_locations)
    monkeypatch.setattr(live, "_api_key", lambda: "k")
    calls = {"n": 0}

    def boom(url):
        calls["n"] += 1
        raise RuntimeError("down")
    monkeypatch.setattr(live, "_get_json", boom)
    assert live.get_live_city("Testville") is None
    assert live.get_live_city("Testville") is None
    assert calls["n"] == 1                     # failure cached, no hammering


def test_no_key_returns_none(monkeypatch):
    live._cache.clear()
    monkeypatch.setattr(live, "_api_key", lambda: "")
    assert live.get_live_city("Testville") is None


def test_peek_never_fetches(monkeypatch):
    live._cache.clear()
    monkeypatch.setattr(live, "_get_json",
                        lambda url: (_ for _ in ()).throw(AssertionError("fetched")))
    assert live.peek_live_city("Testville") is None


# ---- units: a live number is shown in the right unit or not at all ----------

def _co(monkeypatch, value, unit):
    from app import live
    live._cache.clear()
    monkeypatch.setenv("OPENAQ_API_KEY", "k")
    monkeypatch.setattr(live, "_locations", lambda: {"Delhi": [
        {"location_id": 1, "sensors": {"901": {"parameter": "co", "unit": unit}}}]})
    monkeypatch.setattr(live, "_get_json", lambda url: _payload("co", value, unit))
    out = live.get_live_city("Delhi")
    live._cache.clear()
    return out


def test_live_co_in_micrograms_is_shown_in_milligrams(monkeypatch):
    got = _co(monkeypatch, 770.0, "µg/m³")["concs"]["co"]
    assert got == {"value": 0.77, "unit": "mg/m³"}


def test_old_government_ppb_label_is_read_as_milligrams(monkeypatch):
    assert _co(monkeypatch, 0.8, "ppb")["concs"]["co"] == {"value": 0.8, "unit": "mg/m³"}


def test_a_value_that_is_impossible_for_its_label_is_dropped(monkeypatch):
    assert _co(monkeypatch, 770.0, "ppb") is None


def test_an_unknown_unit_is_dropped(monkeypatch):
    assert _co(monkeypatch, 5.0, "particles/cm³") is None


def test_tiny_government_co_labelled_micrograms_is_milligrams(monkeypatch):
    assert _co(monkeypatch, 1.6, "µg/m³")["concs"]["co"] == {"value": 1.6, "unit": "mg/m³"}


def test_the_time_given_is_that_of_the_oldest_reading_used(monkeypatch):
    live.reset()
    station = {"sensors": {"901": {"parameter": "pm25", "unit": "µg/m³"}}}
    monkeypatch.setattr(live, "_locations",
                        lambda: {"Testville": [{"location_id": 7, **station}, {"location_id": 8, **station}]})
    monkeypatch.setattr(live, "_api_key", lambda: "k")
    old, new = _payload(hours_ago=20), _payload(hours_ago=1)
    ignored = _payload(hours_ago=30)                 # too old to be used, so not reported
    old["results"] += ignored["results"]
    monkeypatch.setattr(live, "_get_json", lambda url: new if url.endswith("/8/latest") else old)
    out = live.get_live_city("Testville")
    assert out["last_updated"] == old["results"][0]["datetime"]["utc"]


def test_the_pages_say_the_live_time_is_the_oldest_reading():
    from pathlib import Path
    for page in ("index.html", "summary.html"):
        html = (Path("app/templates") / page).read_text()
        assert "oldest reading used" in html and "updated $" not in html


def test_the_chat_is_told_the_live_time_is_the_oldest_reading(monkeypatch):
    import agents.tools as tools
    monkeypatch.setattr(live, "get_live_city", lambda c: {
        "concs": {"pm25": {"value": 40.0, "unit": "µg/m³"}},
        "last_updated": "2026-12-23T11:30:00+00:00", "stations": 2})
    block = json.loads(tools.get_city_snapshot("Delhi"))["live"]
    assert block["oldest_reading_at"] == "2026-12-23T11:30:00+00:00"
