"""Faults found in the December 2026 audit."""
import asyncio
import json
import time

import pytest
from fastapi.testclient import TestClient

from agents import alerts, tools
from agents.agent import data_analyst_agent, health_advisor_agent
from agents.aqi import ARCHIVE_UNITS, daily_index, overall_aqi
from app import cpcb_feed, live, main, weather

client = TestClient(main.app)


def test_the_fast_daily_index_equals_the_index_worked_out_day_by_day():
    daily = tools._daily()
    daily = daily[daily["city"].isin(["Delhi", "Kochi", "Itanagar"])]
    slow = {}
    for (city, day), g in daily.groupby(["city", "date"]):
        try:
            slow[city, day] = overall_aqi(dict(zip(g["parameter"], g["mean"].astype(float))), ARCHIVE_UNITS)[0]
        except ValueError:
            pass
    fast = {(r.city, r.date): r.aqi for r in daily_index(daily).itertuples()}
    assert fast == slow and len(fast) > 1000


def test_ranking_every_city_against_last_year_is_quick():
    tools._daily()
    tools._daily_index.cache_clear()
    main._yoy_ranking_cached.cache_clear()
    began = time.process_time()
    assert main.yoy_ranking(7)["cities_compared"] > 20
    assert time.process_time() - began < 1     # took 3 s, which was 40 to 60 s on the live server


def test_alerts_are_worked_out_once_a_day(monkeypatch):
    monkeypatch.setattr(alerts, "_last", None)
    runs = []
    monkeypatch.setattr(alerts, "_find_alerts", lambda: runs.append(1) or [{"city": "Delhi"}])
    alerts.get_active_alerts().clear()
    assert alerts.get_active_alerts() == [{"city": "Delhi"}] and len(runs) == 1
    monkeypatch.setattr(alerts, "_today", lambda: __import__("datetime").date(2030, 1, 1))
    alerts.get_active_alerts()
    assert len(runs) == 2


def test_a_made_up_city_is_refused_without_a_download_or_a_trace(monkeypatch):
    def never(*a, **k):
        raise AssertionError("fetched for a city that does not exist")
    monkeypatch.setattr(cpcb_feed, "_load", never)
    monkeypatch.setattr(live, "_fetch", never)
    monkeypatch.setattr(weather, "_fetch", never)
    for path in ("aqi", "snapshot", "weather", "trust"):
        assert client.get(f"/api/{path}?city=Nowhere").status_code == 404
    assert "error" in json.loads(tools.get_city_snapshot("Nowhere"))
    live.get_live_city("Nowhere"), weather.get_weather("Nowhere")
    assert not {"Nowhere"} & (set(live._cache) | set(live._city_locks) | set(weather._cache))


def test_a_city_is_found_however_it_is_typed(monkeypatch):
    monkeypatch.setattr(live, "get_live_city", lambda c: None)
    assert client.get("/api/aqi?city=dELHI").json()["city"] == "Delhi"
    assert json.loads(tools.get_city_snapshot(" pune "))["city"] == "Pune"


def test_openaq_is_not_asked_when_the_government_feed_covers_the_city(monkeypatch):
    monkeypatch.setattr(cpcb_feed, "get_city", lambda c, allow_fetch=True: {
        "subs": {"pm25": 380, "pm10": 200, "no2": 40}, "stations": 5, "last_updated": "2026-12-25T21:00:00+05:30"})
    monkeypatch.setattr(live, "get_live_city", lambda c: pytest.fail("asked OpenAQ"))
    snap = json.loads(tools.get_city_snapshot("Delhi"))
    assert snap["live_index"]["aqi"] == 380
    assert snap["advice_level"]["key"] in ("very_poor", "severe")     # advice follows the air now
    assert client.get("/api/snapshot?city=Delhi").status_code == 200


def test_tools_run_beside_the_server_and_keep_their_descriptions():
    import threading
    from agents.agent import off_loop

    def probe(city: str, days: int = 3) -> str:
        """What the model reads."""
        return threading.current_thread().name
    assert asyncio.run(off_loop(probe)("Delhi")) != threading.current_thread().name
    from google.adk.tools import FunctionTool
    for tool in [*data_analyst_agent.tools, *health_advisor_agent.tools]:
        plain, wrapped = (FunctionTool(f)._get_declaration().model_dump(exclude={"response", "response_json_schema"})
                          for f in (tool.__wrapped__, tool))
        assert plain == wrapped


def test_conversations_are_forgotten_and_long_ones_start_afresh(monkeypatch):
    monkeypatch.setattr(main, "MAX_SESSIONS", 2)
    monkeypatch.setattr(main, "MAX_TURNS", 2)
    main._turns.clear()

    async def go():
        a = (await main._open_session(None)).id
        assert (await main._open_session(a)).id == a
        fresh = (await main._open_session(a)).id
        assert fresh != a
        await main._open_session(None)
        assert (await main._open_session(a)).id != a     # dropped: only two are kept
        assert (await main._open_session("made-up")).id != "made-up"
        assert len(main._turns) == 2
    asyncio.run(go())
    assert client.post("/api/ask", json={"question": "hi", "session_id": "x" * 65}).status_code == 422


def test_the_rate_limit_follows_the_visitor_on_render(monkeypatch):
    from types import SimpleNamespace
    request = SimpleNamespace(client=None, headers={"cf-connecting-ip": "9.9.9.9", "x-forwarded-for": "1.1.1.1, 9.9.9.9, 10.0.0.1"})
    monkeypatch.setenv("RENDER", "true")
    assert main._client_id(request) == "9.9.9.9"
    monkeypatch.delenv("RENDER")
    assert main._client_id(request) == "10.0.0.1"     # elsewhere that header could be forged


def test_the_server_warms_up_and_survives_a_failed_step(monkeypatch):
    done = []
    monkeypatch.setattr(main.cpcb_feed, "get_city", lambda c: 1 / 0)
    monkeypatch.setattr(main, "get_active_alerts", lambda: done.append("alerts"))
    main._warm_up()
    assert done == ["alerts"]


def test_small_routes():
    assert client.get("/healthz").json()["ok"] and client.head("/healthz").status_code == 200
    assert "Disallow: /api/" in client.get("/robots.txt").text
    assert client.get("/favicon.ico").headers["content-type"] == "image/png"
    lost = client.get("/city/<b>x")
    assert lost.status_code == 404 and "/dashboard" in lost.text and "<b>x" not in lost.text


def test_the_calendar_opens_on_the_newest_year():
    got = client.get("/api/calendar?city=Delhi").json()
    assert got["year"] == got["years_available"][-1] and got["days"]


def test_a_year_comparison_needs_enough_days_on_both_sides(monkeypatch):
    from datetime import date, timedelta
    end = date(2026, 12, 20)
    then = [(end - timedelta(days=365 + i), 100) for i in range(7)]
    monkeypatch.setattr(tools, "daily_index_for", lambda c: sorted(then + [(end, 50)]))
    assert "error" in json.loads(tools.get_year_over_year("Delhi"))


def test_a_city_silent_for_months_is_not_compared_as_if_it_were_current():
    from datetime import date
    assert tools.daily_index_for("Imphal")[-1][0] > date(2025, 1, 1)
    got = json.loads(tools.get_year_over_year("Imphal"))
    newest = tools._daily()["date"].max().date()
    if (newest - tools.daily_index_for("Imphal")[-1][0]).days > 14:
        assert "error" in got
