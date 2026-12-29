"""What the chat adds around the agents: who and where the question is about, and the data
behind an answer in a form the page can draw."""
from __future__ import annotations

import json
import re
from datetime import date, datetime

from agents import tools as data_tools
from agents.agent import TOOLS
from agents.health_guidance import GUIDANCE, forecast_advice
from agents.weather_tools import MAX_HOURS, get_hourly_weather, get_pollutant_levels, get_week_weather

# Chosen from a list and never typed, so nothing personal is sent or can carry instructions.
PROFILES = {
    "me": "a healthy adult",
    "child": "a child",
    "older": "an older adult",
    "asthma": "someone with asthma or another lung condition",
    "heart": "someone with a heart condition",
    "pregnant": "someone who is pregnant",
    "runner": "someone who runs or exercises outdoors",
    "school": "a school deciding for its pupils",
}
# The person's row in the site's own advice table; anyone without one gets the general advice.
CONDITION_FOR = {"child": "children", "school": "children", "older": "elderly", "asthma": "asthma",
                 "heart": "heart", "runner": "outdoor_workers"}
CARDS = {"get_outlook": "outlook", "compare_cities": "compare", "get_best_time": "best_time",
         "get_history": "history", "get_forecast": "forecast", "get_hourly_weather": "hourly_weather",
         "get_week_weather": "week_weather", "get_pollutant_levels": "pollutants"}
ABOUT_WEATHER = re.compile(r"\b(rain\w*|weather|umbrella|drizzl\w*|shower\w*|storm\w*|thunder\w*|fog\w*|temperature|hot|heat|"
                           r"cold|warm|wind\w*|humid\w*|sunny|cloud\w*|uv|barish|baarish|mausam)\b")
# plans and open questions about a day: the weather and the air both answer these
ABOUT_A_DAY = re.compile(r"\b(be like|is it like|clothes|laundry|wear|picnic|match|cricket|trek\w*|hike|wedding|weekend|"
                         r"travel\w*|trip|drive|driving|go out|outing)\b")
WEEKDAYS = "monday tuesday wednesday thursday friday saturday sunday".split()
POLLUTANTS = {"pm25": r"pm\s?2[.,]?5", "pm10": r"pm\s?10", "o3": r"ozone|o3", "no2": r"no2|nitrogen dioxide",
              "so2": r"so2|sulphur dioxide|sulfur dioxide", "co": r"carbon monoxide"}
SHOWN = {"pm25": "PM2.5", "pm10": "PM10", "o3": "Ozone", "no2": "NO2", "so2": "SO2", "co": "Carbon monoxide"}
NEXT_HOURS = re.compile(r"next\s+(?:(\d{1,2})\s+)?(?:hours?|hrs?)\b")
SOURCE = re.compile(r"\(source: (.+?)(?:, page (\d+))?\)$", re.M)


def state_for(profile: str | None, city: str | None) -> dict:
    return {"profile": PROFILES.get(profile or "", "nobody in particular"),
            "page_city": (data_tools.city_name(city) if city else None) or "none"}


def plain_answer(question: str, city: str | None, profile: str | None) -> tuple[str, dict | None] | None:
    """What the data says for the cities in the question, else the city on the page, written by
    code and not by a model: (text, forecast card). None when there is no city or no data."""
    asked = question.lower()
    for other, name in data_tools.OTHER_NAMES.items():
        asked = re.sub(rf"\b{other}\b", name.lower(), asked)
    found = {c: re.search(rf"\b{re.escape(c.lower())}\b", asked) for c in json.loads(data_tools.list_cities())}
    cities = sorted((c for c, at in found.items() if at), key=lambda c: found[c].start())[:3]
    page = data_tools.city_name(city) if city else None
    cities = cities or ([page] if page else [])
    lines, card, advice = [], None, None
    weather_asked, day_asked = bool(ABOUT_WEATHER.search(asked)), bool(ABOUT_A_DAY.search(asked))
    tomorrow = "tomorrow" in asked
    pollutants = [p for p, words in POLLUTANTS.items() if re.search(rf"\b(?:{words})\b", asked)]
    if re.search(r"\bpollutants?\b|\bconcentrations?\b", asked):
        pollutants = pollutants or list(POLLUTANTS)
    weather_card = None
    for name in cities:
        if pollutants and not tomorrow and (told := _plain_levels(name, pollutants)):
            lines.append(told[0])
            card = told[1]
            continue
        if (weather_asked or day_asked) and (told := _plain_weather(name, asked)):
            lines.append(told[0])
            card = weather_card = told[1]
            if not day_asked:
                continue
        now = json.loads(data_tools.get_city_snapshot(name))
        if "error" in now:
            continue
        ahead = json.loads(data_tools.get_outlook(name, 3))
        lines.append(_plain_city(name, now, ahead, tomorrow))
        if ahead.get("outlook"):
            card = weather_card or {"type": "card", "kind": "outlook", "data": ahead}
        level = (now.get("advice_level") or {}).get("key")
        if tomorrow and ahead.get("outlook"):       # advice for the day asked about, not for now
            level = forecast_advice(ahead["outlook"][0])["key"]
        advice = GUIDANCE[CONDITION_FOR.get(profile or "", "general")].get(level)
    if not lines:
        return None
    if len(cities) > 1:
        card = advice = None       # one city's chart or advice would look like the whole answer
    if advice:
        lines.append(". ".join(advice["dos"] + advice["donts"]) + ".")    # the summary repeats these
    return "\n\n".join(["The AI model is not available right now, so this is the data itself, without the AI.", *lines]), card


def _plain_levels(name: str, wanted: list[str]) -> tuple[str, dict] | None:
    got = json.loads(get_pollutant_levels(name))
    now = got.get("now")
    rows = [r for r in (now["levels"] if now else got.get("latest_full_day", {}).get("levels", []))
            if r["pollutant"] in wanted]
    if not rows:
        return None
    if now:
        said = [f"{SHOWN[r['pollutant']]} about {r['average_level']} {r['unit']} averaged over {r['averaged_over']}, "
                f"{r['times_who_guideline']} times WHO's guideline" for r in rows]
        at = datetime.fromisoformat(now["as_of"])
        return (f"{name}, up to {at:%H:%M} on {at.day} {at:%B}: " + "; ".join(said) + ".",
                {"type": "card", "kind": "pollutants", "data": got})
    said = [f"{SHOWN[r['pollutant']]} {r['daily_mean']} {r['unit']}" for r in rows]
    return (f"{name} on {got['latest_full_day']['date']}, the latest full day (no live reading now): " + "; ".join(said) + ".",
            {"type": "card", "kind": "pollutants", "data": got})


def _plain_weather(name: str, asked: str) -> tuple[str, dict] | None:
    """The rain in the hours asked about, or tomorrow's or today's weather."""
    span = NEXT_HOURS.search(asked)
    if span:
        hours = max(1, min(int(span[1] or 1), MAX_HOURS))      # say only what was looked at
        got = json.loads(get_hourly_weather(name, hours))
        if "error" in got:
            return None
        rain = next(v for k, v in reversed(got.items()) if k.startswith("rain_in_the_next"))
        chance = rain["highest_hourly_chance_pct"]
        ahead = f"next {hours} hours" if hours > 1 else "next hour"
        text = (f"{name}, {ahead}: {rain['verdict']}"
                + (f", with a highest hourly chance of {chance}%" if chance is not None else "")
                + (f" and about {rain['total_mm']} mm in all, most of it around {rain['wettest_hour']}"
                   if rain["wettest_hour"] else "") + ".")
        return text, {"type": "card", "kind": "hourly_weather", "data": got}
    got = json.loads(get_week_weather(name))
    if "error" in got:
        return None
    named = "tomorrow" if "tomorrow" in asked else next(
        (w for w in WEEKDAYS if re.search(rf"\b{w}\b", asked)), "saturday" if "weekend" in asked else "today")
    day = next((d for d in got["days"] if named in (d["day"].lower(), WEEKDAYS[date.fromisoformat(d["date"]).weekday()])),
               got["days"][0])
    text = (f"{name} {day['day']}: {day['sky']}, {day['temp_min_c']} to {day['temp_max_c']} \u00b0C, "
            f"{day['rain_mm']} mm of rain expected"
            + (f" with a highest hourly chance of {day['rain_chance_pct']}%" if "rain_chance_pct" in day else "") + ".")
    return text, {"type": "card", "kind": "week_weather", "data": got}


def _plain_city(name: str, now: dict, ahead: dict, tomorrow: bool = False) -> str:
    live = now.get("live_index")
    if live:
        at = datetime.fromisoformat(live["as_of"])
        text = (f"{name} now: air quality index {live['aqi']} ({live['category']}), from {live['stations']} "
                f"government station{'s' if live['stations'] != 1 else ''}, {at:%H:%M} on {at.day} {at:%B}.")
    elif "aqi" in now:
        text = (f"{name}: air quality index {now['aqi']} ({now['aqi_category']}) on {now['data_as_of']}, "
                "the latest day in the archive. There is no live reading at the moment.")
    else:
        text = f"{name}: there is no air quality index at the moment."
    if ahead.get("outlook"):
        day = ahead["outlook"][0]
        change = {"better": ", better than now", "worse": ", worse than now",
                  "about the same": ", about the same as now"}.get(day.get("compared_with_now"), "")
        on = date.fromisoformat(day["date"])
        coming = (f"Forecast for {on.day} {on:%B}: {day['aqi']} ({day['category']}){change}. "
                  f"Likely range {day['aqi_low']} to {day['aqi_high']}.")
        text = f"{name}. {coming}\n\n{text}" if tomorrow else f"{text}\n\n{coming}"
    return text


def real_calls(event) -> list:
    """Without the names a model now and then makes up."""
    return [c for c in event.get_function_calls() if c.name in TOOLS]


def said(event) -> str:
    """The whole text of an event. An answer can come in several parts, and text beside a
    tool call is the model thinking aloud and not an answer."""
    if event.get_function_calls() or not (event.content and event.content.parts):
        return ""
    return "".join(p.text for p in event.content.parts if getattr(p, "text", None) and not getattr(p, "thought", None))


def _result(response) -> str:
    """ADK wraps a plain string result as {"result": ...}."""
    payload = response.response
    return payload.get("result", "") if isinstance(payload, dict) else str(payload)


def extras(event) -> list[dict]:
    """The frames to send for the tool results in an event: cards to draw, and sources."""
    out = []
    for response in event.get_function_responses():
        text = _result(response)
        name = getattr(response, "name", None)
        if name == "retrieve_guidelines":
            found = list(dict.fromkeys(SOURCE.findall(text if isinstance(text, str) else "")))
            if found:
                out.append({"type": "sources", "sources": [{"title": t, "page": int(p) if p else None} for t, p in found]})
        elif name in CARDS:
            try:
                data = json.loads(text)
            except (TypeError, ValueError):
                continue
            if "error" not in data and "pm25_only" not in data:      # that card draws an index
                out.append({"type": "card", "kind": CARDS[name], "data": data})
    return out
