"""OpenAQ allows 60 requests a minute and 2,000 an hour. The app must stay inside
that, and being told to wait must not leave a city without live data for 45 minutes."""
from datetime import datetime, timezone

import httpx
import pytest

import agents.alerts as alerts
import app.live as live


class Clock:
    t = 1_000_000.0

    def __call__(self):
        return self.t

    def sleep(self, seconds):
        self.t += seconds


@pytest.fixture
def openaq(monkeypatch):
    """A fake OpenAQ with 36 cities of 4 stations each, and a clock we control."""
    live.reset()
    clock, calls = Clock(), []
    locations = {f"City{i}": [{"location_id": i * 10 + j,
                               "sensors": {"1": {"parameter": "pm25", "unit": "µg/m³"}}}
                              for j in range(4)] for i in range(36)}

    def get(url):
        calls.append(clock.t)
        return {"results": [{"sensorsId": 1, "value": 40.0,
                             "datetime": {"utc": datetime.now(timezone.utc).isoformat()}}]}

    monkeypatch.setattr(live, "_locations", lambda: locations)
    monkeypatch.setattr(live, "_api_key", lambda: "k")
    monkeypatch.setattr(live, "_now", clock)
    monkeypatch.setattr(live, "_sleep", clock.sleep)
    monkeypatch.setattr(live, "_get_json", get)
    yield clock, calls, list(locations)
    live.reset()


def _most_in(calls, window):
    return max(sum(1 for c in calls if t <= c < t + window) for t in calls)


def _limited(url, seconds="30"):
    response = httpx.Response(429, headers={"x-ratelimit-reset": seconds},
                              request=httpx.Request("GET", url))
    raise httpx.HTTPStatusError("429", request=response.request, response=response)


def test_asking_for_every_city_at_once_stays_inside_the_limit(openaq):
    _, calls, cities = openaq
    for city in cities:
        live.get_live_city(city)
    assert _most_in(calls, 60) <= 60


def test_the_background_sweep_reaches_every_city_without_breaking_the_limit(openaq):
    _, calls, cities = openaq
    live._sweep(cities)
    assert all(live.peek_live_city(c) for c in cities)
    assert _most_in(calls, 60) <= 60


def test_the_sweep_leaves_room_for_the_city_someone_opens(openaq):
    clock, calls, cities = openaq
    seen = []

    def sleep(seconds):
        if not seen:
            seen.append(live.get_live_city("City35"))
        clock.sleep(seconds)
    live._sleep = sleep
    live._sweep(cities[:20])
    assert seen[0] is not None


def test_being_told_to_wait_is_not_remembered_as_no_data(openaq, monkeypatch):
    clock, calls, _ = openaq
    working = live._get_json
    monkeypatch.setattr(live, "_get_json", _limited)
    assert live.get_live_city("City1") is None
    monkeypatch.setattr(live, "_get_json", working)
    assert live.get_live_city("City1") is None and calls == []   # still waiting, no request
    clock.sleep(31)
    assert live.get_live_city("City1")["stations"] == 4


def test_the_last_reading_stays_up_while_openaq_makes_us_wait(openaq, monkeypatch):
    clock, _, _ = openaq
    first = live.get_live_city("City1")
    clock.sleep(live.TTL_SECONDS + 1)
    monkeypatch.setattr(live, "_get_json", _limited)
    assert live.get_live_city("City1") == first
    assert live.peek_live_city("City1") == first


def test_alerts_read_the_archive_and_ask_openaq_nothing(openaq):
    _, calls, _ = openaq
    alerts.get_active_alerts()
    assert calls == []
