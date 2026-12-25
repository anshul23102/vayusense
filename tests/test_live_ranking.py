"""\"Which city is worst right now\" is answered from the hourly feed, not from old daily means."""
import json

from agents import agent, tools
from tests.test_cpcb_feed import feed, rows  # noqa: F401


def test_cities_are_ranked_by_the_live_index_and_the_rest_are_named(feed):  # noqa: F811
    feed(rows("Pune", "A", pm25=150, pm10=100, no2=40) + rows("Delhi", "B", pm25=340, pm10=260, no2=50))
    out = json.loads(tools.get_live_ranking())
    assert [r["city"] for r in out["ranking"]] == ["Delhi", "Pune"]
    assert out["ranking"][0] == {**out["ranking"][0], "aqi": 340, "category": "Very poor", "stations": 1}
    assert out["ranking"][0]["as_of"] and out["cities_with_live_index"] == 2
    assert out["cities_without_live_index"] == len(out["no_live_index"]) == 34
    assert "Mumbai" in out["no_live_index"] and "Delhi" not in out["no_live_index"]


def test_only_the_asked_number_of_cities_is_returned_from_either_end(feed):  # noqa: F811
    feed(rows("Pune", "A", pm25=150, pm10=100, no2=40) + rows("Delhi", "B", pm25=340, pm10=260, no2=50))
    assert [r["city"] for r in json.loads(tools.get_live_ranking(1))["ranking"]] == ["Delhi"]
    assert [r["city"] for r in json.loads(tools.get_live_ranking(1, cleanest=True))["ranking"]] == ["Pune"]


def test_when_the_feed_is_down_it_says_so(feed):  # noqa: F811
    feed([])
    out = json.loads(tools.get_live_ranking())
    assert "error" in out and "get_active_alerts_tool" in out["error"]


def test_the_analyst_is_told_to_use_it_for_now():
    assert "get_live_ranking" in agent.data_analyst_agent.instruction
