"""Analyst tools for questions that used to take many calls or had no answer: the best hours
to go out, several cities side by side, and any period in the archive."""
from __future__ import annotations

import json
from datetime import date
from functools import lru_cache
from pathlib import Path

import pandas as pd

from vayudata.hours import OUT as PROFILE, REPORT, windows

from . import tools
from .aqi import category

MAX_CITIES = 6
ROOT = Path(__file__).resolve().parents[1]


@lru_cache(maxsize=1)
def _profile() -> pd.DataFrame:
    return pd.read_parquet(ROOT / PROFILE)


def _clock(hour: int) -> str:
    return f"{hour % 12 or 12} {'am' if hour % 24 < 12 else 'pm'}"


def get_best_time(city: str) -> str:
    """The hours of the day when a city's PM2.5 is usually lowest and highest at this time of
    year. Use this for "when should I run / walk / open the windows / send the kids out".

    Args:
        city: City name, e.g. "Delhi".
    """
    known = tools.city_name(city)
    if known is None:
        return json.dumps({"error": f"no data for city '{city}'"})
    month = tools._today().month
    p = _profile()
    hours = p[(p["city"] == known) & (p["month"] == month)].set_index("hour")["ratio"]
    if len(hours) < 24:
        return json.dumps({"error": f"too few hourly readings to say for {known} at this time of year"})
    awake = windows(hours).loc[5:20]            # from 5 am to 11 pm
    pct = lambda v: round((float(v) - 1) * 100)
    spell = lambda start: {"from": _clock(start), "to": _clock(start + 3), "pct_vs_day_average": pct(awake[start])}
    tested = json.loads((ROOT / REPORT).read_text())
    return json.dumps({
        "city": known, "month": tools._today().strftime("%B"), "pollutant": "pm25",
        "usually_cleanest": spell(int(awake.idxmin())), "usually_worst": spell(int(awake.idxmax())),
        "early_morning": spell(6), "test": tested,
        "note": "a usual daily pattern from station hours since 2025, not a forecast for a given day. "
                "When the day's level is Poor or worse, the cleanest hours are still polluted"})


def compare_cities(cities: list[str]) -> str:
    """Put two to six cities side by side: the index now, the latest daily PM2.5, the index
    forecast for tomorrow and the change since last year. Use this for any "A or B" question.

    Args:
        cities: City names, e.g. ["Delhi", "Mumbai"].
    """
    rows, unknown = [], []
    for name in list(dict.fromkeys(cities))[:MAX_CITIES]:
        known = tools.city_name(name)
        if known is None:
            unknown.append(name)
            continue
        snap = json.loads(tools.get_city_snapshot(known))
        ahead = json.loads(tools.get_outlook(known, 1)).get("outlook") or [None]
        year = json.loads(tools.get_year_over_year(known))
        pm25 = snap.get("pollutants", {}).get("pm25", {})
        now = snap.get("live_index")
        rows.append({
            "city": known,
            "index_now": now and {k: now[k] for k in ("aqi", "category", "dominant", "as_of", "stations")},
            "latest_daily": {"date": snap.get("data_as_of"), "aqi": snap.get("aqi"), "category": snap.get("aqi_category"),
                             "pm25_mean": pm25.get("daily_mean"), "pm25_times_who": pm25.get("times_who_limit")},
            "tomorrow": ahead[0] and {k: ahead[0][k] for k in ("date", "aqi", "category", "aqi_low", "aqi_high")},
            "pct_change_vs_last_year": year.get("pct_change")})
    return json.dumps({"cities": rows, "not_covered": unknown,
                       "note": "compare like with like: index_now with index_now, daily with daily"})


def _pm25_history(city: str, first: date, last: date) -> str | None:
    """2023 and most of 2024 have PM2.5 alone, too little for an index but not nothing."""
    d = tools._daily()
    d = d[(d["city"] == city) & (d["parameter"] == "pm25") & (d["mean"] > 0)
          & d["date"].between(str(first), str(last))]
    if d.empty:
        return None
    who = tools.WHO_24H["pm25"]
    show = lambda r: {"date": str(r["date"].date()), "pm25": round(float(r["mean"]), 1),
                      "times_who_guideline": round(float(r["mean"]) / who, 1)}
    asked = (last - first).days + 1
    pm25 = {"unit": "\u00b5g/m\u00b3", "average": round(float(d["mean"].mean()), 1),
            "average_times_who_guideline": round(float(d["mean"].mean()) / who, 1), "days_with_pm25": len(d),
            "worst_day": show(d.loc[d["mean"].idxmax()]), "best_day": show(d.loc[d["mean"].idxmin()]),
            "who_24h_guideline": who}
    if asked <= 14:
        pm25["days"] = [show(r) for _, r in d.sort_values("date").iterrows()]
    return json.dumps({
        "city": city, "from": str(first), "to": str(last), "days_asked": asked, "pm25_only": pm25,
        "say_this": "there is no air quality index for this period, because only PM2.5 was recorded; "
                    f"PM2.5 is on record for {len(d)} of {asked} days"})


def get_history(city: str, start_date: str, end_date: str = "") -> str:
    """The daily air quality index of a city over any past period: average, best and worst day
    and days in each category, with every day listed when the period is a fortnight or less.
    Use this for "what was it on ...", festivals, months, seasons and years.

    Args:
        city: City name, e.g. "Delhi".
        start_date: First day, as YYYY-MM-DD.
        end_date: Last day, as YYYY-MM-DD. Leave empty for a single day.
    """
    known = tools.city_name(city)
    if known is None:
        return json.dumps({"error": f"no data for city '{city}'"})
    try:
        first = date.fromisoformat(start_date)
        last = date.fromisoformat(end_date) if end_date else first
    except ValueError:
        return json.dumps({"error": "dates must be written YYYY-MM-DD"})
    if last < first:
        first, last = last, first
    every = tools.daily_index_for(known)
    if not every:
        return json.dumps({"error": f"no index on record for {known}"})
    days = [(d, a) for d, a in every if first <= d <= last]
    covered = {"record_starts": str(every[0][0]), "record_ends": str(every[-1][0])}
    if not days:
        return _pm25_history(known, first, last) or json.dumps(
            {"error": f"no index for {known} in that period", **covered})
    worst, best = max(days, key=lambda x: x[1]), min(days, key=lambda x: x[1])
    counts: dict[str, int] = {}
    for _, a in days:
        counts[category(a)["label"]] = counts.get(category(a)["label"], 0) + 1
    show = lambda x: {"date": str(x[0]), "aqi": x[1], "category": category(x[1])["label"]}
    out = {"city": known, "from": str(first), "to": str(last), "days_asked": (last - first).days + 1,
           "days_with_index": len(days), "average_aqi": round(sum(a for _, a in days) / len(days)),
           "worst_day": show(worst), "best_day": show(best), "days_in_category": counts, **covered}
    if (last - first).days < 14:
        out["days"] = [show(x) for x in days]
    if out["days_with_index"] < out["days_asked"]:
        out["say_this"] = (f"only {out['days_with_index']} of {out['days_asked']} days have an index, "
                           "so the worst, best and average describe only those days")
    return json.dumps(out)
