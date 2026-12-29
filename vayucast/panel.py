"""One row per series, issue day and horizon: what was known that day, and what happened.

The model predicts the change from today, in logs, so "no change" is its starting point.
"""
from __future__ import annotations

import numpy as np
import pandas as pd

from vayucast.weather import LEADS

WEEK = tuple(range(1, 8))
# The archive runs up to six days late, so seven days from today is up to thirteen from its end.
# Weather for a day is known at most seven days before it, so a day counted from the archive as
# eight or more is only fair to use, or to score, when it is within seven days of today.
HORIZONS = tuple(range(1, 14))
WEATHER = ["wind", "wind_u", "wind_v", "rain", "temp", "rh"]
FIRES = ["fires", "fire_frp", "fire_frp_west", "fire_frp_north"]
HISTORY = ["today", "lag1", "lag2", "lag3", "lag7", "week", "month"]
CALENDAR = ["doy_sin", "doy_cos", "h", "city_code", "parameter_code"]
PARAMETERS = ["pm25", "pm10", "no2", "so2", "o3", "co"]


def _history(daily: pd.DataFrame) -> pd.DataFrame:
    """Per series on a full calendar, so that 'yesterday' is yesterday and not the last row."""
    frames = []
    for (city, parameter), g in daily.groupby(["city", "parameter"], sort=True):
        values = g.assign(date=pd.to_datetime(g["date"])).set_index("date")["mean"]
        values = values.where(values > 0).sort_index().asfreq("D")
        log = np.log1p(values)
        d = pd.DataFrame({"date": values.index, "today": log.to_numpy()})
        for n in (1, 2, 3, 7):
            d[f"lag{n}"] = (log.shift(n) - log).to_numpy()
        d["week"] = (log.rolling(7, min_periods=3).mean() - log).to_numpy()
        d["month"] = (log.rolling(30, min_periods=10).mean() - log).to_numpy()
        frames.append(d.assign(city=city, parameter=parameter))
    return pd.concat(frames, ignore_index=True)


def _fire_window(fires: pd.DataFrame) -> pd.DataFrame:
    """Sum of the three days up to and including each day, for every day the files cover."""
    f = fires.assign(date=pd.to_datetime(fires["date"]))
    last = pd.Timestamp(year=f["date"].max().year, month=12, day=31)
    days = pd.date_range(f["date"].min(), last)
    frames = []
    for city, g in f.groupby("city"):
        sums = g.set_index("date")[FIRES].reindex(days, fill_value=0).rolling(3, min_periods=1).sum()
        frames.append(sums.rename_axis("date").reset_index().assign(city=city))
    return pd.concat(frames, ignore_index=True)


def build(daily: pd.DataFrame, weather: pd.DataFrame, fires: pd.DataFrame | None = None,
          horizons=HORIZONS) -> pd.DataFrame:
    history = _history(daily)
    weather = weather.assign(date=pd.to_datetime(weather["date"]))
    actual = history[["city", "parameter", "date", "today"]].rename(
        columns={"date": "target_date", "today": "then"})
    frames = []
    for h in horizons:
        rows = history.dropna(subset=["today"]).assign(h=h)
        rows["target_date"] = rows["date"] + pd.Timedelta(days=h)
        rows = rows.merge(actual, on=["city", "parameter", "target_date"], how="left")
        rows["target"] = rows.pop("then") - rows["today"]
        # the newest forecast that already existed h days before; reanalysis where none was kept
        lead = next((n for n in LEADS if n >= h), LEADS[-1])
        at = lambda n: (weather[weather["lead"] == n].drop(columns="lead")
                        .set_index(["city", "date"])[WEATHER])
        chosen = at(lead).combine_first(at(0)).combine_first(at(-1)).reset_index().rename(columns={"date": "target_date"})
        frames.append(rows.merge(chosen, on=["city", "target_date"], how="left"))
    out = pd.concat(frames, ignore_index=True)
    if fires is not None:
        out = out.merge(_fire_window(fires), on=["city", "date"], how="left")
        covered = out["date"] <= pd.to_datetime(fires["date"]).max() + pd.offsets.YearEnd(0)
        out.loc[covered, FIRES] = out.loc[covered, FIRES].fillna(0)
    doy = out["target_date"].dt.dayofyear
    out["doy_sin"] = np.sin(2 * np.pi * doy / 365.25)
    out["doy_cos"] = np.cos(2 * np.pi * doy / 365.25)
    out["city_code"] = out["city"].astype("category").cat.codes
    out["parameter_code"] = out["parameter"].map({p: i for i, p in enumerate(PARAMETERS)})
    return out
