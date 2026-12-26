"""How PM2.5 moves through a normal day, per city and month: `python -m vayudata.hours`.

Each station-hour is divided by that station's mean for the day, so the table holds the shape
of a day and not its level. It says when a city's air is usually at its best; it is a habit,
not a forecast. The shape is learned on 2025 and checked on 2026 before both are stored.
"""
from __future__ import annotations

import json
from pathlib import Path

import pandas as pd

HOURLY = Path("data/hourly")
OUT = Path("data/processed/hourly_profile.parquet")
REPORT = Path("benchmark/hourly_profile.json")
FROM, TEST_FROM = "2025-01-01", "2026-01-01"
MIN_HOURS = 20          # of a station's day, or its mean is not the mean of the day
MIN_DAYS = 60           # station-days behind a city's month
WINDOW = 3              # hours


def shares(hourly: pd.DataFrame) -> pd.DataFrame:
    """Valid PM2.5 hours of full days, as a multiple of the station's mean that day."""
    d = hourly[(hourly["parameter"] == "pm25") & hourly["valid"] & (hourly["hour"] >= FROM)]
    day = d["hour"].dt.normalize()
    by_day = d.groupby([d["station_id"], day])["value"]
    mean, full = by_day.transform("mean"), by_day.transform("size") >= MIN_HOURS
    keep = full & (mean > 0)
    return pd.DataFrame({"day": day, "month": d["hour"].dt.month, "hour": d["hour"].dt.hour,
                         "ratio": d["value"] / mean})[keep]


def profile(s: pd.DataFrame) -> pd.DataFrame:
    g = s.groupby(["month", "hour"])["ratio"]
    out = g.agg(ratio="median", days="size").reset_index()
    return out[out["days"] >= MIN_DAYS]


def windows(hours: pd.Series, size: int = WINDOW) -> pd.Series:
    """Mean ratio of the `size` hours starting at each hour, for windows within one day."""
    return hours.sort_index().rolling(size).mean().shift(1 - size).dropna()


def check(s: pd.DataFrame) -> list[tuple[float, float]]:
    """(chosen window, evening window 20 to 23) on 2026 days, for months learned in 2025."""
    past, later = profile(s[s["day"] < TEST_FROM]), s[s["day"] >= TEST_FROM]
    out = []
    for month, p in past.groupby("month"):
        actual = later[later["month"] == month]
        if len(p) < 24 or len(actual) < 24 * MIN_DAYS:
            continue
        start = windows(p.set_index("hour")["ratio"]).loc[5:20].idxmin()
        mean = lambda first: float(actual.loc[actual["hour"].between(first, first + WINDOW - 1), "ratio"].mean())
        out.append((mean(start), mean(20)))
    return out


def main() -> None:
    tables, tested = [], []
    for f in sorted(HOURLY.glob("*.parquet")):
        s = shares(pd.read_parquet(f, columns=["station_id", "parameter", "hour", "value", "valid"]))
        if s.empty:
            continue
        tables.append(profile(s).assign(city=f.stem))
        tested += check(s)
    out = pd.concat(tables, ignore_index=True)
    out["ratio"] = out["ratio"].round(3)
    out.to_parquet(OUT, index=False)
    t = pd.DataFrame(tested, columns=["chosen", "evening"])
    report = {"learned_on": "2025", "tested_on": "2026", "city_months": len(t), "window_hours": WINDOW,
              "best_window_vs_day_pct": round(100 * (t["chosen"].mean() - 1)),
              "evening_vs_day_pct": round(100 * (t["evening"].mean() - 1)),
              "share_below_day_mean_pct": round(100 * (t["chosen"] < 1).mean())}
    REPORT.write_text(json.dumps(report, indent=1) + "\n")
    print(out["city"].nunique(), "cities", len(out), "rows", report)


if __name__ == "__main__":
    main()
