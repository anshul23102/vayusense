"""Early Warning System -- surfaces three kinds of "needs attention right
now" signal across every tracked city, closing the two problem-statement
requirements no other feature in the app addresses: "generate ... alerts"
and "identify patterns, trends, and anomalies".

Deliberately built on statistics the pipeline already computes and already
trusts elsewhere: category() and times_who_limit are exactly what
get_archive_snapshot() already returns per pollutant, and the rolling z-score
is a column of the same daily table. This
module adds no new statistics, only a new lens on ones already tested.
"""
from __future__ import annotations

import json
from datetime import date
from threading import Lock

from .aqi import CATEGORIES, category, pollutant_label
from .tools import _daily, _today, city_rows, get_archive_snapshot, list_cities

CATEGORY_BREACH = {"moderate", "poor", "very_poor", "severe"}  # AQI 101 and up
WHO_BREACH_MULTIPLE = 2.0
# The pipeline's own "anomaly" boolean is cut at |zscore| > 2.0 for a
# different purpose (dropping sensor faults from the merged archive) and
# includes negative-direction days. Alerts use a separate, lower,
# positive-only cutoff: a spike worth telling someone about, not a
# statistically-flagged data-quality day.
ANOMALY_ZSCORE_MIN = 1.5
# An alert is about now. Readings older than this raise none; younger ones say their date.
ALERT_MAX_AGE_DAYS = 14

_CATEGORY_RANK = {c["key"]: i for i, c in enumerate(CATEGORIES)}


def too_old(day: str) -> bool:
    return not _recent(day)


def _recent(day: str) -> bool:
    return (_today() - date.fromisoformat(day[:10])).days <= ALERT_MAX_AGE_DAYS


def _on(day: str) -> str:
    d = date.fromisoformat(day[:10])
    return f"{d.day} {d:%b %Y}"


def _category_alert(city: str, snap: dict) -> dict | None:
    cat_label = snap.get("aqi_category")
    if not cat_label:
        return None
    cat_key = category(snap["aqi"])["key"]
    if cat_key not in CATEGORY_BREACH or not _recent(snap["data_as_of"]):
        return None
    return {
        "city": city,
        "city_slug": city.lower(),
        "type": "category_breach",
        "severity": cat_key,
        "aqi": snap["aqi"],
        "pollutant": snap["aqi_dominant"],
        "message": f"{city}'s AQI was {cat_label} ({snap['aqi']}) on {_on(snap['data_as_of'])}, "
                   f"driven by {pollutant_label(snap['aqi_dominant'])}.",
    }


def _who_breach_alerts(city: str, snap: dict) -> list[dict]:
    out = []
    for param, p in snap.get("pollutants", {}).items():
        times = p.get("times_who_limit")
        if times is not None and times >= WHO_BREACH_MULTIPLE and _recent(p["latest_date"]):
            label = pollutant_label(param)
            out.append({
                "city": city,
                "city_slug": city.lower(),
                "type": "who_breach",
                "pollutant": param,
                "times_who": times,
                "message": f"{city}'s {label} was {times}x the WHO 24-hour guideline on "
                           f"{_on(p['latest_date'])}.",
            })
    return out


def _isnan(v) -> bool:
    # Avoids importing pandas/numpy just for a null check; NaN is the only
    # float value unequal to itself.
    return v != v


def _anomaly_alerts(city: str) -> list[dict]:
    d = city_rows(city)
    if d.empty:
        return []
    out = []
    for param, grp in d.groupby("parameter"):
        grp = grp.sort_values("date")
        last = grp.iloc[-1]
        z = last.get("zscore")
        if z is None or _isnan(z):
            continue
        day = str(last["date"])[:10]
        if z >= ANOMALY_ZSCORE_MIN and _recent(day):
            label = pollutant_label(param)
            out.append({
                "city": city,
                "city_slug": city.lower(),
                "type": "anomaly",
                "pollutant": param,
                "zscore": round(float(z), 1),
                "message": f"{city}'s {label} spiked to {round(float(z), 1)} standard "
                           f"deviations above its rolling baseline on {_on(day)}.",
            })
    return out


_last: tuple | None = None  # (data, day, alerts)
_working = Lock()


def get_active_alerts() -> list[dict]:
    """The alerts change only with the data or the day, so they are worked out once for each."""
    global _last
    data, day = _daily(), _today()
    with _working:      # visitors who arrive together wait for one answer
        if _last is None or _last[0] is not data or _last[1] != day:
            _last = (data, day, _find_alerts())
        return list(_last[2])


def _find_alerts() -> list[dict]:
    """Every current alert across all tracked cities, worst-first.

    Sort key: category breaches (ranked severe > very poor > poor >
    moderate) come first for a given city, then WHO breaches by descending
    multiple, then anomalies by descending z-score. Across cities, category
    breaches as a group sort before WHO breaches as a group, which sort
    before anomalies as a group, so the most actionable signal always leads.
    """
    cities = json.loads(list_cities())
    alerts: list[dict] = []
    for city in cities:
        try:
            snap = json.loads(get_archive_snapshot(city))
        except Exception:
            continue
        if "error" in snap:
            continue
        cat_alert = _category_alert(city, snap)
        if cat_alert:
            alerts.append(cat_alert)
        alerts.extend(_who_breach_alerts(city, snap))
        alerts.extend(_anomaly_alerts(city))

    def sort_key(a: dict):
        type_rank = {"category_breach": 0, "who_breach": 1, "anomaly": 2}[a["type"]]
        if a["type"] == "category_breach":
            secondary = -_CATEGORY_RANK.get(a["severity"], 0)
        elif a["type"] == "who_breach":
            secondary = -a["times_who"]
        else:
            secondary = -a["zscore"]
        return (type_rank, secondary)

    alerts.sort(key=sort_key)
    return alerts


def get_active_alerts_tool() -> str:
    """Get every current air-quality alert across all tracked cities: AQI
    category breaches, WHO 24-hour guideline exceedances, and statistically
    detected pollutant spikes, worst-first. Use this when asked about
    active alerts, warnings, or "what needs attention right now" across
    cities, rather than for a single city's routine status (use
    get_city_snapshot for that)."""
    alerts = get_active_alerts()
    return json.dumps({"count": len(alerts), "alerts": alerts})
