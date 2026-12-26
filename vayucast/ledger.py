"""A record of forecasts as they were published, filled in once the day has been measured.

Backtests are run by the person who built the model; this is what visitors were shown. Each
rebuild adds the forecasts it publishes and fills in the days the archive has reached since.
"""
from __future__ import annotations

from pathlib import Path

import pandas as pd

LEDGER = Path("data/processed/forecast_ledger.parquet")
METHOD = "blend"
KEEP_DAYS = 120
RECENT_DAYS = 30
ENOUGH_DAYS = 10                   # issue days to have scored before drawing a conclusion: one
                                   # day's forecasts share its weather, so 500 of them are not 500 tests
WORST_COVERAGE = 0.65              # of an 80% range
KEY = ["city", "parameter", "issued", "date"]
COLUMNS = KEY + ["start", "value", "low", "high", "actual"]


def update(ledger: pd.DataFrame | None, forecasts: pd.DataFrame, daily: pd.DataFrame) -> pd.DataFrame:
    measured = daily.assign(date=pd.to_datetime(daily["date"])).query("mean > 0")
    measured = measured[["city", "parameter", "date", "mean"]]
    new = forecasts[forecasts["method"] == METHOD].copy()
    new["date"] = pd.to_datetime(new["date"])
    new["issued"] = new.groupby(["city", "parameter"])["date"].transform("min") - pd.Timedelta(days=1)
    new = new.merge(measured.rename(columns={"date": "issued", "mean": "start"}),
                    on=["city", "parameter", "issued"]).assign(actual=float("nan"))
    old = ledger if ledger is not None and len(ledger) else new.iloc[:0]
    # a forecast already on record is never replaced: a rerun must not rewrite what was shown
    out = pd.concat([old[COLUMNS], new[COLUMNS]], ignore_index=True).drop_duplicates(KEY, keep="first")
    out = out[out["issued"] >= measured["date"].max() - pd.Timedelta(days=KEEP_DAYS)]
    seen = out.merge(measured, on=["city", "parameter", "date"], how="left")["mean"].to_numpy()
    return out.assign(actual=seen).sort_values(KEY).reset_index(drop=True)


def summary(ledger: pd.DataFrame, city: str | None = None, days: int = RECENT_DAYS) -> dict:
    """How the forecasts of recent days turned out, against "it stays as it was"."""
    if city:
        ledger = ledger[ledger["city"].str.lower() == city.lower()]
    d = ledger.dropna(subset=["actual"])
    if len(d):
        d = d[d["date"] > d["date"].max() - pd.Timedelta(days=days)]
    out = {"scored": int(len(d)), "issue_days": int(d["issued"].nunique()),
           "enough": d["issued"].nunique() >= ENOUGH_DAYS, "waiting": int(ledger["actual"].isna().sum())}
    if d.empty:
        return out
    d = d.assign(miss=(d["value"] - d["actual"]).abs(), same=(d["start"] - d["actual"]).abs())
    by = d.groupby("parameter")[["miss", "same"]].mean()
    by = by[by["same"] > 0]
    inside = (d["actual"] >= d["low"]) & (d["actual"] <= d["high"])
    return {**out, "from": str(d["date"].min().date()), "to": str(d["date"].max().date()),
            "error_removed_pct": round(float((1 - by["miss"] / by["same"]).mean() * 100), 1),
            "inside_range_pct": round(float(inside.mean() * 100), 1),
            "mae": {p: round(float(v), 2) for p, v in by["miss"].items()}}


def warnings(ledger: pd.DataFrame) -> list[str]:
    """What a person should look at. It never stops a publish: a bad week is not a broken model."""
    s = summary(ledger)
    if not s["enough"]:
        return []
    out = []
    if s["error_removed_pct"] < 0:
        out.append(f"recent forecasts did worse than \"no change\" ({s['error_removed_pct']}%)")
    if s["inside_range_pct"] < 100 * WORST_COVERAGE:
        out.append(f"only {s['inside_range_pct']}% of days fell inside the 80% range")
    return out


def main() -> None:
    s = pd.read_parquet(LEDGER)
    print("Track record of published forecasts:", summary(s))
    for message in warnings(s):
        print(f"::warning::{message}")


if __name__ == "__main__":
    main()
