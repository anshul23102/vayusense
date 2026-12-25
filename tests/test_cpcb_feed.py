"""The government (CPCB) feed gives sub-index scores, not concentrations."""
import json
from datetime import datetime, timedelta, timezone

import pytest
from fastapi.testclient import TestClient

from agents import tools
from agents.aqi import concentration_for, pollutant_aqi
from app import cpcb_feed, live
from app.main import app

client = TestClient(app)
IST = timezone(timedelta(hours=5, minutes=30))


def stamp(hours_old=1):
    return (datetime.now(IST) - timedelta(hours=hours_old)).strftime("%d-%m-%Y %H:00:00")


def rows(city, station, hours_old=1, **subs):
    names = {"pm25": "PM2.5", "pm10": "PM10", "no2": "NO2", "o3": "OZONE", "co": "CO", "so2": "SO2"}
    return [{"city": city, "station": station, "pollutant_id": names[p], "last_update": stamp(hours_old),
             "avg_value": "NA" if v is None else str(v)} for p, v in subs.items()]


@pytest.fixture
def feed(monkeypatch):
    calls = []

    def use(records):
        cpcb_feed.reset()
        monkeypatch.setenv("DATA_GOV_IN_API_KEY", "test-key")
        monkeypatch.setattr(cpcb_feed, "_download", lambda key: calls.append(key) or records)
        return calls
    yield use
    cpcb_feed.reset()


@pytest.mark.parametrize("param,value,unit", [("pm25", 100, "ugm3"), ("pm10", 300, "ugm3"),
                                              ("no2", 60, "ugm3"), ("co", 1.5, "mgm3"), ("pm25", 300, "ugm3")])
def test_a_sub_index_turns_back_into_its_concentration(param, value, unit):
    back = concentration_for(param, pollutant_aqi(param, value, unit))
    assert back == pytest.approx(value, rel=0.03)


def test_city_figure_averages_only_stations_that_can_carry_an_index(feed):
    feed(rows("Delhi", "A", pm25=200, no2=40, o3=20) + rows("Delhi", "B", pm25=300, no2=60, o3=None, co=50)
         + rows("Delhi", "thin", pm25=999))
    got = cpcb_feed.get_city("Delhi")
    assert got["subs"] == {"pm25": 250, "no2": 50, "o3": 20, "co": 50} and got["stations"] == 2


def test_no_key_old_rows_or_too_few_pollutants_give_nothing(feed, monkeypatch):
    feed(rows("Delhi", "A", hours_old=10, pm25=200, no2=40, o3=20) + rows("Mumbai", "B", pm25=80, no2=20))
    assert cpcb_feed.get_city("Delhi") is None and cpcb_feed.get_city("Mumbai") is None
    monkeypatch.delenv("DATA_GOV_IN_API_KEY")
    cpcb_feed.reset()
    assert cpcb_feed.get_city("Delhi") is None


def test_one_download_serves_every_city_and_failures_do_not_raise(feed, monkeypatch):
    calls = feed(rows("Delhi", "A", pm25=200, no2=40, o3=20))
    cpcb_feed.get_city("Delhi"), cpcb_feed.get_city("Mumbai"), cpcb_feed.get_city("Delhi", allow_fetch=False)
    assert len(calls) == 1
    cpcb_feed.reset()

    def boom(key):
        raise RuntimeError("down")
    monkeypatch.setattr(cpcb_feed, "_download", boom)
    assert cpcb_feed.get_city("Delhi") is None


def test_the_index_uses_the_feed_and_shows_no_made_up_concentrations(feed, monkeypatch):
    feed(rows("Delhi", "A", pm25=250, no2=40, o3=20))
    monkeypatch.setattr(live, "get_live_city", lambda city: None)
    got = client.get("/api/aqi?city=Delhi").json()
    assert got["aqi"] == 250 and got["dominant"] == "pm25" and got["source"] == "live"
    assert got["provider"] == "cpcb" and got["concs"] == {} and got["stations"] == 1
    assert got["live_partial"] is None and "CPCB" in got["basis"]


def test_a_thin_openaq_reading_never_replaces_daily_means_under_the_feed_figure(feed, monkeypatch):
    feed(rows("Delhi", "A", pm25=250, no2=40, o3=20))
    monkeypatch.setattr(live, "get_live_city", lambda city: {
        "concs": {"pm25": {"value": 999.0, "unit": "µg/m³"}}, "last_updated": datetime.now(IST).isoformat(), "stations": 1})
    snap = client.get("/api/snapshot?city=Delhi").json()
    assert snap["pollutants"]["pm25"]["source"] == "archive" and snap["pollutants"]["pm25"]["daily_mean"] != 999.0
    assert client.get("/api/trust?city=Delhi").json()["live"]["provider"] == "cpcb"


def test_the_chat_agent_is_told_the_same_live_index(feed):
    feed(rows("Delhi", "A", pm25=250, no2=40, o3=20))
    snap = json.loads(tools.get_city_snapshot("Delhi"))
    assert snap["live_index"]["aqi"] == 250 and snap["live_index"]["category"] == "Poor"


def test_pages_do_not_pair_a_live_score_with_an_archive_level():
    text = client.get("/city/delhi").text
    assert "a.provider==='cpcb'" in text


def test_the_request_names_the_app_because_the_server_stalls_the_default_client(monkeypatch):
    seen = {}

    class Reply:
        def raise_for_status(self): pass
        def json(self): return {"records": []}
    monkeypatch.setattr(cpcb_feed.httpx, "get", lambda url, **kw: seen.update(kw) or Reply())
    cpcb_feed._download("k")
    assert seen["headers"]["User-Agent"].startswith("VayuSense")


def test_cities_the_feed_covers_are_not_fetched_from_openaq_or_reported_as_waiting(feed, monkeypatch):
    feed(rows("Delhi", "A", pm25=250, no2=40, o3=20) + rows("Mumbai", "B", pm25=80, no2=20, o3=10))
    asked = []
    monkeypatch.setattr(live, "get_live_city", lambda city: None)
    monkeypatch.setattr(live, "refresh_in_background", lambda cities: asked.extend(cities))
    monkeypatch.setattr(live, "pending", lambda cities: len([c for c in cities if c == "Mumbai"]))
    got = client.get("/api/aqi?city=Delhi").json()
    assert "Mumbai" not in asked and "Kochi" in asked
    assert "still arriving" not in got["ranking_basis"]


def test_the_agent_gets_one_live_source_when_the_feed_covers_the_city(feed, monkeypatch):
    feed(rows("Delhi", "A", pm25=250, no2=40, o3=20))
    monkeypatch.setattr(live, "get_live_city", lambda city: {
        "concs": {"pm25": {"value": 254.0, "unit": "µg/m³"}}, "last_updated": datetime.now(IST).isoformat(), "stations": 1})
    snap = json.loads(tools.get_city_snapshot("Delhi"))
    assert "live" not in snap and snap["live_index"]["category"] == "Poor"


def test_a_half_published_hour_does_not_drop_stations_already_read(feed, monkeypatch):
    feed(rows("Delhi", "A", hours_old=2, pm25=200, no2=40, o3=20) + rows("Mumbai", "B", hours_old=2, pm25=80, no2=20, o3=10))
    assert cpcb_feed.get_city("Mumbai")
    newer = rows("Delhi", "A", hours_old=1, pm25=300, no2=None, o3=30)
    monkeypatch.setattr(cpcb_feed, "_download", lambda key: newer)
    cpcb_feed._next_try = 0.0
    delhi = cpcb_feed.get_city("Delhi")
    assert cpcb_feed.get_city("Mumbai")["subs"]["pm25"] == 80
    assert delhi["subs"] == {"pm25": 300, "no2": 40, "o3": 30}
    # the time shown is that of the oldest value used
    assert delhi["last_updated"] < (datetime.now(IST) - timedelta(minutes=90)).isoformat()


def test_readings_past_the_age_limit_are_forgotten(feed, monkeypatch):
    feed(rows("Delhi", "A", hours_old=10, pm25=200, no2=40, o3=20))
    cpcb_feed.get_city("Delhi")
    monkeypatch.setattr(cpcb_feed, "_download", lambda key: [])
    cpcb_feed._next_try = 0.0
    cpcb_feed.get_city("Delhi")
    assert cpcb_feed._rows == []


@pytest.mark.parametrize("already_read", [True, False])
def test_a_stalled_feed_does_not_keep_the_page_waiting(feed, monkeypatch, already_read):
    import threading
    import time
    feed(rows("Delhi", "A", pm25=200, no2=40, o3=20))
    if already_read:
        assert cpcb_feed.get_city("Delhi")
    release, started = threading.Event(), []
    newer = rows("Delhi", "A", hours_old=0, pm25=300, no2=50, o3=30)

    def stalled(key):
        started.append(1)
        release.wait(10)
        return newer
    monkeypatch.setattr(cpcb_feed, "_download", stalled)
    monkeypatch.setattr(cpcb_feed, "WAIT_WITH_READINGS", 0.1)
    monkeypatch.setattr(cpcb_feed, "WAIT_WITHOUT", 0.1)
    cpcb_feed._next_try = 0.0
    began = time.time()
    got = cpcb_feed.get_city("Delhi")
    cpcb_feed.get_city("Delhi")
    assert time.time() - began < 2 and len(started) == 1     # one download, shared by all visitors
    assert (got["subs"]["pm25"] == 200) if already_read else got is None
    release.set()
    cpcb_feed._worker.join(5)
    assert cpcb_feed.get_city("Delhi")["subs"]["pm25"] == 300   # the late answer is still used
