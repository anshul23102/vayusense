"""Build benchmark/analysis.json: what changed, the bad spells, and the warnings.

    python -m vayuanalysis.run

Needs the weather of `python -m vayucast.weather`.
"""
from __future__ import annotations

import json
from datetime import datetime, timezone
from pathlib import Path

import numpy as np
import pandas as pd

from vayuanalysis import episodes, trends, warning
from vayucast import panel, run as cast, serve, weather

OUT = Path("benchmark/analysis.json")
STATIONS = Path("data/processed/daily_station.parquet")
SELECT = ("2025-06-01", "2025-11-30")
TEST_START = "2025-12-01"
MOST_OF_A_YEAR = 245     # day of the year (early September): both years then have enough days
PARAMETERS = ("pm25", "pm10", "no2", "so2", "o3", "co")


def trend_years(latest: pd.Timestamp) -> tuple[int, int]:
    """The two years to compare: this one against the last, or, until most of this year has been
    measured, the last two. Without this the comparison would be empty every January."""
    year = latest.year if latest.dayofyear >= MOST_OF_A_YEAR else latest.year - 1
    return year - 1, year


def trend_table(stations: pd.DataFrame, observed: pd.DataFrame, year_a: int, year_b: int) -> list:
    out = []
    for city in sorted(stations["city"].unique()):
        for parameter in PARAMETERS:
            r = trends.compare(stations, observed, city, parameter, year_a, year_b)
            if r:
                out.append(r)
    return out


def warnings_report(daily: pd.DataFrame, weather_days: pd.DataFrame, log=print) -> dict:
    pm = daily[daily["parameter"] == "pm25"]
    rows = panel.build(pm, weather_days, horizons=warning.HORIZONS)
    features = serve.FEATURES
    end = rows.loc[rows["target"].notna(), "date"].max()

    chosen = warning.walk_forward(rows, features, *SELECT)
    threshold = warning.choose_threshold(chosen["probability"], chosen["actual"])
    log(f"warning threshold {threshold}, chosen on {SELECT[0]} to {SELECT[1]}")
    tested = warning.walk_forward(rows, features, TEST_START, str(end.date()))
    scores = {}
    for h, g in tested.groupby("h"):
        scores[int(h)] = {
            "model": warning.score(g["actual"], g["probability"] > threshold, g["bad_today"]),
            "persistence": warning.score(g["actual"], g["bad_today"], g["bad_today"])}

    # what the model says after each city's newest day
    fitted = warning.fit(rows, features)
    newest = rows[rows["date"] == rows.groupby("city")["date"].transform("max")]
    probability = fitted.probability(newest)
    ahead = [{"city": c, "date": str(t.date()), "issued": str(d.date()), "days_ahead": int(h),
              "probability": round(float(p), 2), "warn": bool(p > threshold)}
             for c, t, d, h, p in zip(newest["city"], newest["target_date"], newest["date"],
                                      newest["h"], probability)]
    return {"threshold": threshold, "selected_on": SELECT,
            "tested_on": [TEST_START, str(end.date())], "scores_by_days_ahead": scores,
            "ahead": ahead}


def main() -> None:
    daily = cast.load_daily()
    stations = pd.read_parquet(STATIONS)
    observed = pd.concat([pd.read_parquet(f) for f in
                          sorted((weather.STORE / "observed").glob("*.parquet"))],
                         ignore_index=True)
    latest = daily["date"].max()
    found = [e for _, g in daily[daily["parameter"] == "pm25"].groupby("city")
             for e in episodes.find(g)]
    report = {
        "generated_at": datetime.now(timezone.utc).isoformat(),
        "data_until": str(latest.date()),
        "trends": trend_table(stations, observed, *trend_years(latest)),
        "episodes": {"threshold_pm25": episodes.VERY_POOR_PM25, "list": found},
        "warnings": warnings_report(daily, cast.load_weather(),
                                    log=lambda m: print(m, flush=True)),
    }
    OUT.write_text(json.dumps(report, indent=1))
    print(f"trends {len(report['trends'])}, episodes {len(found)}")


if __name__ == "__main__":
    main()
