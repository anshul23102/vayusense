"""What the chat adds around the agents: who and where the question is about, and the data
behind an answer in a form the page can draw."""
from __future__ import annotations

import json
import re

from agents import tools as data_tools
from agents.agent import TOOLS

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
CARDS = {"get_outlook": "outlook", "compare_cities": "compare", "get_best_time": "best_time",
         "get_history": "history", "get_forecast": "forecast"}
SOURCE = re.compile(r"\(source: (.+?)(?:, page (\d+))?\)$", re.M)


def state_for(profile: str | None, city: str | None) -> dict:
    return {"profile": PROFILES.get(profile or "", "nobody in particular"),
            "page_city": (data_tools.city_name(city) if city else None) or "none"}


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
            if "error" not in data:
                out.append({"type": "card", "kind": CARDS[name], "data": data})
    return out
