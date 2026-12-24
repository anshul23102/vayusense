"""Spells of very bad air.

A day counts when the city's daily PM2.5 is above 120 ug/m3, the start of India's "very poor"
band. An episode is at least two such days, allowing one cleaner day between them.
"""
from __future__ import annotations

import pandas as pd

VERY_POOR_PM25 = 120
SEVERE_PM25 = 250
MIN_DAYS = 2
MAX_GAP = 1      # cleaner (or missing) days that do not end a spell


def find(city_daily: pd.DataFrame, threshold: float = VERY_POOR_PM25) -> list[dict]:
    """Episodes of one city's PM2.5, oldest first."""
    d = city_daily[city_daily["parameter"] == "pm25"].assign(
        date=lambda f: pd.to_datetime(f["date"]))
    bad = d[d["mean"] > threshold].sort_values("date")
    if bad.empty:
        return []
    spell = (bad["date"].diff() > pd.Timedelta(days=MAX_GAP + 1)).cumsum()
    out = []
    for _, g in bad.groupby(spell):
        if len(g) < MIN_DAYS:
            continue
        out.append({"city": str(g["city"].iloc[0]),
                    "start": str(g["date"].iloc[0].date()), "end": str(g["date"].iloc[-1].date()),
                    "days": int(len(g)), "peak": round(float(g["mean"].max()), 1),
                    "severe_days": int((g["mean"] > SEVERE_PM25).sum())})
    return out
