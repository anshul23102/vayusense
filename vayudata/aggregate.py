"""Station days from flagged hours, then city values in which every station counts once."""
from __future__ import annotations

import numpy as np
import pandas as pd

MIN_HOURS = 16
KEYS = ["station_id", "city", "parameter"]
FLAG_COLUMNS = ["impossible", "stuck", "spike", "all_zero", "pm_order", "at_limit", "neighbour"]


def station_daily(flagged: pd.DataFrame) -> pd.DataFrame:
    """One row per station, pollutant and Indian day with at least MIN_HOURS valid hours."""
    d = flagged.drop_duplicates(KEYS + ["hour"]).sort_values(KEYS + ["hour"])
    d = d.assign(date=d["hour"].dt.floor("D"), ok=d["value"].where(d["valid"]),
                 flagged=d[FLAG_COLUMNS].any(axis=1))
    # 8-hour running mean (at least 6 of the 8 hours), for CO and ozone. The result is matched
    # by position, so the groups must be sorted as `d` is: unsorted, pandas orders each key by
    # first appearance, which differs when one station lacks a pollutant that another has.
    d["eight"] = (d.set_index("hour").groupby(KEYS, sort=True, observed=True)["ok"]
                  .rolling("8h", min_periods=6).mean().to_numpy())
    out = d.groupby(KEYS + ["date"], as_index=False, observed=True).agg(
        mean=("ok", "mean"), max=("ok", "max"), count=("ok", "count"),
        flagged_share=("flagged", "mean"), max_8h=("eight", "max"))
    return out[out["count"] >= MIN_HOURS].reset_index(drop=True)


def city_daily(stations: pd.DataFrame) -> pd.DataFrame:
    """City value = median of its station days. Pass reference stations only."""
    keys = ["city", "parameter", "date"]
    g = stations.groupby(keys, observed=True)
    out = g.agg(mean=("mean", "median"), max=("max", "max"), count=("count", "sum"),
                n_stations=("station_id", "nunique"), flagged_share=("flagged_share", "mean"),
                max_8h=("max_8h", "median"))
    out["spread"] = ((g["mean"].quantile(0.75) - g["mean"].quantile(0.25))
                     / out["mean"].replace(0, np.nan)).fillna(0)
    out = out.reset_index()
    # stations that managed at least one full day that month: what could have reported
    month = stations.assign(month=stations["date"].dt.to_period("M"))
    available = month.groupby(["city", "parameter", "month"], observed=True)["station_id"].nunique()
    index = pd.MultiIndex.from_arrays([out["city"], out["parameter"],
                                       out["date"].dt.to_period("M")])
    out["n_available"] = available.reindex(index).to_numpy()
    out["trust"] = np.select(
        [(out["n_stations"] == 1) | (out["flagged_share"] >= 0.2),
         (out["n_stations"] >= 3) & (out["flagged_share"] < 0.05) & (out["spread"] <= 0.5)],
        ["C", "A"], default="B")
    return out


def add_trend(daily: pd.DataFrame) -> pd.DataFrame:
    """7-day rolling mean, and z-score and anomaly flag against each series' whole history."""
    daily = daily.sort_values(["city", "parameter", "date"]).reset_index(drop=True)
    series = daily.groupby(["city", "parameter"])["mean"]
    daily["roll7"] = series.rolling(7, min_periods=1).mean().reset_index(drop=True)
    daily["mu"] = series.transform("mean")
    daily["sigma"] = series.transform("std")
    daily["zscore"] = (daily["mean"] - daily["mu"]) / daily["sigma"]
    daily["anomaly"] = daily["zscore"].abs() > 2.0
    return daily
