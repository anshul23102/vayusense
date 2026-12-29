"""Bring a stored forecast up to today with CPCB's hourly feed (learned and tested in
vayucast/live_correction.py; the shares are in benchmark/live_correction.json)."""
from __future__ import annotations

import json
import math
from datetime import date, datetime
from functools import lru_cache

from app import cpcb_feed
from vayucast.live_correction import MAX_GAP, PARAMETERS, TABLE, correct, expected_now, narrow

from .aqi import concentration_for

LIMIT = math.log(4)     # a feed reading more than 4 times off is more likely a fault than news


@lru_cache(maxsize=1)
def _table() -> dict:
    return json.loads(TABLE.read_text()) if TABLE.exists() else {}


def bring_up_to_date(city: str, parameter: str, rows: list[dict], last_value: float,
                     allow_fetch: bool = True) -> dict | None:
    """Moves the rows after today in place and says what was done, or returns None and leaves
    them alone. `rows` start the day after the last measured one, whose mean was `last_value`."""
    shares = _table().get("shares", {}).get(parameter)
    if parameter not in PARAMETERS or not shares or not rows or last_value <= 0:
        return None
    feed = cpcb_feed.get_city(city, allow_fetch=allow_fetch)
    score = feed["subs"].get(parameter) if feed else None
    if score is None:
        return None
    seen_at = datetime.fromisoformat(feed["last_updated"])
    gap = (seen_at.date() - date.fromisoformat(rows[0]["date"])).days + 1
    if not 1 <= gap <= min(MAX_GAP, len(rows) - 1):
        return None
    now = concentration_for(parameter, score)
    widths = _table().get("widths", {}).get(parameter, {})
    logs = [math.log1p(v) for v in [last_value] + [r["value"] for r in rows[:gap]]]
    expected = expected_now(logs, gap, seen_at.hour + seen_at.minute / 60)
    miss = math.log1p(now) - expected
    if now <= 0 or abs(miss) > LIMIT:
        return None
    for h, row in enumerate(rows, 1):
        if h > gap and f"{gap}-{h}" in shares:       # further than that was never tested
            offset, share = shares[f"{gap}-{h}"]
            for key in ("value", "low", "high"):
                row[key] = round(float(correct(row[key], offset, share, miss)), 1)
            row["low"], row["high"] = (round(float(v), 1) for v in narrow(
                row["value"], row["low"], row["high"], widths.get(f"{gap}-{h}", 1)))
            row["updated_with_live"] = True
    return {"feed_time": feed["last_updated"], "stations": feed["stations"], "days_since_archive": gap,
            "now_24h_estimate": round(now, 1), "forecast_had_expected": round(math.expm1(expected), 1),
            "tested_error_cut_pct": _cut(parameter, gap)}


def _cut(parameter: str, gap: int) -> int | None:
    """How much lower the error for the day after today was with this step, over the test year."""
    found = next((r for r in _table().get("test", []) if r["parameter"] == parameter
                  and r["gap"] == gap and r["days_after_today"] == 1), None)
    return round(100 * (1 - found["mae_corrected"] / found["mae_forecast"])) if found else None


WEEK = TABLE.with_name("week_ahead.json")


@lru_cache(maxsize=1)
def _week() -> dict:
    return json.loads(WEEK.read_text()) if WEEK.exists() else {}


def _tested(days_behind: int) -> dict:
    """The test for an archive that many days behind; up to five is the ordinary case."""
    return _week() if days_behind <= 5 else _week().get("late", {}).get(str(days_behind), {"shown_days": 0})


def shown_days(days_behind: int = 0) -> int:
    """How many days from today passed the test (benchmark/week_ahead_score.py), so may be shown."""
    return _tested(days_behind).get("shown_days", 3)


def day_accuracy(days_from_today: int, days_behind: int = 0) -> dict | None:
    """How the index forecast for that many days ahead did over the test year."""
    row = next((r for r in _tested(days_behind).get("days", []) if r["days_from_today"] == days_from_today), None)
    return row and {k: row[k] for k in ("right_category_pct", "within_one_category_pct", "same_as_today_pct",
                                        "typical_error", "range_held_pct", "poor_or_worse_days_foreseen_pct")}


def index_test() -> dict | None:
    """How the index forecast for tomorrow did over the test year, with data four days old."""
    found = next((r for r in _table().get("index_test", []) if r["gap"] == 4 and r["days_after_today"] == 1), None)
    return found and {
        "period": _table()["scored_on"], "cases": found["n"],
        "tomorrow_right_category_pct": round(100 * found["right_category"]),
        "tomorrow_within_one_category_pct": round(100 * found["within_one_category"]),
        "assuming_no_change_right_category_pct": round(100 * found["same_as_today_right_category"])}
