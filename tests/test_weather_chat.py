"""Rain, weather and pollutant levels in the chat, with and without the AI."""
import json
from datetime import datetime

import pytest

from agents import checker, weather_tools
from app import chat, cpcb_feed, weather
from tests.test_weather_forecast import at_1440, payload, serve  # noqa: F401

T = lambda day, hour: datetime(2026, 7, day, hour)


@pytest.fixture
def rain_at_five(at_1440):  # noqa: F811
    """14:40 now; 4 mm between 17:00 and 18:00, 0.6 mm between 08:00 and 09:00 tomorrow."""
    serve(at_1440, payload(rain={T(10, 18): 4.0, T(11, 9): 0.6}, chance={T(10, 18): 85, T(11, 9): 45},
                           code={T(10, 18): 63, T(11, 9): 61}))
    return at_1440


def test_the_next_hour_and_the_next_ten_are_different_answers(rain_at_five):
    got = json.loads(weather_tools.get_hourly_weather("Delhi", 10))
    assert got["rain_in_the_next_hour"]["verdict"] == "rain is unlikely"
    ten = got["rain_in_the_next_10_hours"]
    assert (ten["verdict"], ten["highest_hourly_chance_pct"], ten["wettest_hour"]) == ("rain is likely", 85, "Friday 5 pm")
    assert got["hours"][0]["hour"] == "Friday 2 pm"          # the hour we are in still counts


def test_a_named_day_and_a_day_out_of_reach(rain_at_five):
    got = json.loads(weather_tools.get_hourly_weather("Delhi", day="2026-07-11"))
    assert len(got["hours"]) == 24 and got["rain_over_these_hours"]["verdict"] == "rain is possible"
    assert "2026-07-16" in json.loads(weather_tools.get_hourly_weather("Delhi", day="2026-08-01"))["error"]


def test_the_week_names_its_days(rain_at_five):
    days = json.loads(weather_tools.get_week_weather("Delhi"))["days"]
    assert [d["day"] for d in days[:3]] == ["today", "tomorrow", "Sunday"] and len(days) == 7


def test_results_fit_what_the_advisor_is_handed(rain_at_five):
    from agents.agent import MAX_FACT_CHARS
    for out in (weather_tools.get_hourly_weather("Delhi", 24), weather_tools.get_week_weather("Delhi")):
        assert len(out) < MAX_FACT_CHARS


def test_without_a_forecast_the_tools_say_so(at_1440):  # noqa: F811
    serve(at_1440, None)
    assert "error" in json.loads(weather_tools.get_hourly_weather("Delhi"))
    assert "error" in json.loads(weather_tools.get_week_weather("Atlantis"))


def test_levels_are_concentrations_with_their_averaging_time(monkeypatch):
    monkeypatch.setattr(cpcb_feed, "get_city", lambda c, **k: {
        "subs": {"pm25": 200, "o3": 50, "nh3": 9}, "last_updated": "2026-12-29T01:00:00+05:30", "stations": 4})
    now = json.loads(weather_tools.get_pollutant_levels("Delhi"))["now"]["levels"]
    assert [(p["pollutant"], p["average_level"], p["averaged_over"]) for p in now] == [
        ("pm25", 90.0, "24 hours"), ("o3", 50.0, "8 hours")]
    assert now[0]["times_who_guideline"] == 6.0


def test_with_no_model_a_rain_question_is_answered_about_rain(rain_at_five):
    said, card = chat.plain_answer("Is it going to rain in the next 10 hours?", "Delhi", None)
    assert "rain is likely" in said and "85%" in said and "air quality" not in said
    assert card["kind"] == "hourly_weather"
    assert checker.check(said, [json.dumps(card["data"]), "next 10 hours"])["unsupported"] == []
    said, _ = chat.plain_answer("Will it rain in the next hour?", "Delhi", None)
    assert "next hour: rain is unlikely" in said
    said, card = chat.plain_answer("What will the weather be tomorrow?", "Delhi", None)
    assert "Delhi tomorrow" in said and card["kind"] == "week_weather"


def test_with_no_model_tomorrow_comes_first_and_advice_is_not_repeated(monkeypatch):
    monkeypatch.setattr(chat.data_tools, "get_city_snapshot", lambda c: json.dumps({"live_index": {
        "aqi": 313, "category": "Very poor", "stations": 57, "as_of": "2026-12-26T17:00:00+05:30"},
        "advice_level": {"key": "very_poor"}}))
    monkeypatch.setattr(chat.data_tools, "get_outlook", lambda c, d: json.dumps({"outlook": [
        {"date": "2026-12-27", "aqi": 80, "category": "Satisfactory", "main_pollutant": "pm25", "aqi_low": 60, "aqi_high": 110}]}))
    said, _ = chat.plain_answer("Is it safe to run tomorrow?", "Delhi", None)
    assert said.index("80 (Satisfactory)") < said.index("313") and "purifier" not in said
    said, _ = chat.plain_answer("Is it safe to run now?", "Delhi", None)
    assert said.count("Run an air purifier indoors") <= 1 and "run an air purifier indoors" not in said


def test_with_no_model_pollutants_plans_and_named_days_are_understood(rain_at_five):
    rain_at_five.setattr(cpcb_feed, "get_city", lambda c, **k: {
        "subs": {"pm25": 200, "o3": 50, "pm10": 90}, "last_updated": "2026-07-10T14:00:00+05:30", "stations": 4})
    said, card = chat.plain_answer("How much ozone is in the air?", "Delhi", None)
    assert "Ozone about 50.0" in said and "PM2.5" not in said and card["kind"] == "pollutants"
    said, card = chat.plain_answer("Can I dry clothes outside on Sunday?", "Delhi", None)
    assert "Delhi Sunday" in said and "Delhi now" in said and card["kind"] == "week_weather"
    said, _ = chat.plain_answer("Will it rain on Friday?", "Delhi", None)      # that is today
    assert "Delhi today" in said and "air quality" not in said
