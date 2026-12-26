"""What the chat adds around the agents: who and where the question is about, and the data
behind an answer in a form the page can draw."""
from __future__ import annotations

import json
import re
from datetime import date, datetime

from agents import tools as data_tools
from agents.agent import TOOLS
from agents.health_guidance import GUIDANCE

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
         "get_history": "history", "get_forecast": "forecast"}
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
    for name in cities:
        now = json.loads(data_tools.get_city_snapshot(name))
        if "error" in now:
            continue
        ahead = json.loads(data_tools.get_outlook(name, 3))
        lines.append(_plain_city(name, now, ahead))
        if ahead.get("outlook"):
            card = {"type": "card", "kind": "outlook", "data": ahead}
        advice = GUIDANCE[CONDITION_FOR.get(profile or "", "general")].get((now.get("advice_level") or {}).get("key"))
    if not lines:
        return None
    if len(cities) > 1:
        card = advice = None       # one city's chart or advice would look like the whole answer
    if advice:
        lines.append(advice["summary"] + " " + ". ".join(advice["dos"]) + ".")
    return "\n\n".join(["The AI model is busy, so this is the data itself, without the AI.", *lines]), card


def _plain_city(name: str, now: dict, ahead: dict) -> str:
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
        text += (f"\n\nForecast for {on.day} {on:%B}: {day['aqi']} ({day['category']}){change}. "
                 f"Likely range {day['aqi_low']} to {day['aqi_high']}.")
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
