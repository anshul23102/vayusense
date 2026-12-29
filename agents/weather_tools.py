"""Analyst tools for the weather ahead, by the hour and by the day, and for how much of each
pollutant is in the air."""
from __future__ import annotations

import json
from datetime import date, datetime, timedelta

from app import cpcb_feed, weather

from . import tools
from .aqi import ARCHIVE_UNITS, category, concentration_for

MAX_HOURS = 24
UNIT_WORDS = {"ugm3": "\u00b5g/m\u00b3", "mgm3": "mg/m\u00b3"}
AVERAGED_OVER = {"co": "8 hours", "o3": "8 hours"}      # the rest: 24 hours, as CPCB's index does
WHO = tools.WHO_24H | {"co": 10.0}                       # WHO's 8-hour level, to match the average


def _clock(iso: str) -> str:
    hour = int(iso[11:13])
    return f"{hour % 12 or 12} {'am' if hour < 12 else 'pm'}"


def _spoken(iso: str) -> str:
    return f"{date.fromisoformat(iso[:10]):%A} {_clock(iso)}"


def _rain(hours: list[dict]) -> dict:
    out = weather.rain_over(hours)
    out["wettest_hour"] = out["wettest_hour"] and _spoken(out["wettest_hour"])
    return out


def _about(found: dict) -> dict:
    out = {"city": found["city"], "now": found["now"], "forecast_from": "Open-Meteo", "fetched_at": found["issued_at"]}
    if found["source"] == "stored":
        out["say_this"] = (f"the live weather service did not answer, so this is the forecast saved at "
                           f"{found['issued_at'].replace('T', ' ')}")
    return out


def _find(city: str) -> tuple[dict | None, str]:
    known = tools.city_name(city)
    if known is None:
        return None, json.dumps({"error": f"no data for city '{city}'"})
    found = weather.get_forecast(known)
    return found, json.dumps({"error": f"no weather forecast for {known} at the moment"})


def get_hourly_weather(city: str, hours: int = 12, day: str = "") -> str:
    """The weather hour by hour: rain and its chance, temperature, sky, wind and UV. Use this for
    "will it rain in the next hour / next 10 hours / tonight / on Friday evening", for fog, heat
    or cold at a time of day, and for planning anything outdoors.

    Args:
        city: City name, e.g. "Delhi".
        hours: How many hours ahead from now (1 to 24). Not used when day is given.
        day: A whole day as YYYY-MM-DD, today or up to six days ahead. Leave empty to start now.
    """
    found, error = _find(city)
    if found is None:
        return error
    now = datetime.fromisoformat(found["now"])
    if day:
        rows = [h for h in found["hours"] if h["time"][:10] == day and
                datetime.fromisoformat(h["time"]) + timedelta(hours=1) > now]
        if not rows:
            return json.dumps({"error": f"no hourly forecast for {day}; it covers {found['days'][0]['date']} "
                                        f"to {found['days'][-1]['date']}"})
        spans = {"rain_over_these_hours": rows}
    else:
        hours = max(1, min(int(hours), MAX_HOURS))
        ahead = lambda n: [h for h in found["hours"] if datetime.fromisoformat(h["time"]) + timedelta(hours=1) > now
                           and datetime.fromisoformat(h["time"]) < now + timedelta(hours=n)]
        rows = ahead(hours)
        spans = {"rain_in_the_next_hour": ahead(1)}
        if hours > 1:
            spans[f"rain_in_the_next_{hours}_hours"] = rows
    return json.dumps({
        **_about(found), **{name: _rain(span) for name, span in spans.items()},
        "hours": [{"hour": _spoken(h["time"]) if i == 0 or h["time"][11:13] == "00" else _clock(h["time"]),
                   "sky": h["sky"], "temp_c": h["temp_c"], "feels_c": h["feels_c"],
                   "rain_chance_pct": h["rain_chance_pct"], "rain_mm": h["rain_mm"], "wind_kmh": h["wind_kmh"],
                   "uv": h["uv"]} for i, h in enumerate(rows)],
        "note": "each hour is named by its start. A chance of rain is for that one hour, over the city centre"})


def get_week_weather(city: str) -> str:
    """The weather for today and the next six days: highs and lows, rain and its chance, sky,
    wind, UV, sunrise and sunset. Use this for "what will the weather be tomorrow / this week /
    at the weekend", "which day will it rain" and what to wear or plan.

    Args:
        city: City name, e.g. "Delhi".
    """
    found, error = _find(city)
    if found is None:
        return error
    today = date.fromisoformat(found["days"][0]["date"])
    keep = ("temp_max_c", "temp_min_c", "feels_max_c", "sky", "rain_mm", "rain_chance_pct",
            "wind_max_kmh", "humidity_pct", "uv_max", "sunrise", "sunset")
    days = []
    for d in found["days"]:
        on = date.fromisoformat(d["date"])
        ahead = (on - today).days
        row = {"day": {0: "today", 1: "tomorrow"}.get(ahead, f"{on:%A}"), "date": d["date"]}
        row |= {k: d[k] for k in keep if d[k] is not None}
        if d["rain_hours"]:
            row["wet_hours"] = f"{len(d['rain_hours'])} between {_clock('x' * 11 + d['rain_hours'][0])} and " \
                               f"{_clock('x' * 11 + d['rain_hours'][-1])}"
        days.append(row)
    return json.dumps({**_about(found), "days": days,
                       "note": "rain_chance_pct is the highest single hour's. Days further ahead are less certain"})


def get_pollutant_levels(city: str) -> str:
    """How much of each pollutant is in a city's air: PM2.5, PM10, NO2, SO2, O3 and CO as
    concentrations, beside WHO's guideline. Use this for "what is the PM2.5 / ozone / NO2 level",
    "what is in the air" and "which pollutant is worst".

    Args:
        city: City name, e.g. "Delhi".
    """
    known = tools.city_name(city)
    if known is None:
        return json.dumps({"error": f"no data for city '{city}'"})
    feed = cpcb_feed.get_city(known)
    now = []
    for p, score in sorted((feed or {}).get("subs", {}).items(), key=lambda x: -x[1]):
        if p not in ARCHIVE_UNITS or not 0 < score <= 500:
            continue
        level = concentration_for(p, score)
        now.append({"pollutant": p, "average_level": round(level, 1), "unit": UNIT_WORDS[ARCHIVE_UNITS[p]],
                    "averaged_over": AVERAGED_OVER.get(p, "24 hours"), "sub_index": score,
                    "category": category(score)["label"], "who_guideline": WHO[p],
                    "times_who_guideline": round(level / WHO[p], 1)})
    snap = json.loads(tools.get_archive_snapshot(known))
    daily = [{"pollutant": p, "daily_mean": v.get("daily_mean"), "unit": UNIT_WORDS[ARCHIVE_UNITS[p]],
              "times_who_guideline": v.get("times_who_limit")}
             for p, v in snap.get("pollutants", {}).items() if p in ARCHIVE_UNITS]
    if not now and not daily:
        return json.dumps({"error": f"no pollutant levels for {known}"})
    out = {"city": known, "latest_full_day": {"date": snap.get("data_as_of"), "levels": daily}}
    if now:
        out["now"] = {"as_of": feed["last_updated"], "stations": feed["stations"], "levels": now,
                      "how": "worked out from the government's hourly index scores, so each is an average over "
                             "the hours up to that time and approximate, not a reading of this minute"}
    else:
        out["say_this"] = "there is no live reading at the moment, so these are the latest full day's averages"
    return json.dumps(out)
