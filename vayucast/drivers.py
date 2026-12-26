"""Why the forecast says what it says: how much each input moves it.

Exact Shapley values over four groups of inputs, for the weather-aware model. The starting
point is the same city and season with ordinary (median) weather and a level that has been flat, so
each share reads as "compared with ordinary weather for the time of year". The shares add up to
the whole difference. The blend's other half, Chronos-3, is not explained by this.
"""
from __future__ import annotations

from itertools import combinations
from math import factorial

import numpy as np
import pandas as pd

GROUPS = {"wind": ["wind", "wind_u", "wind_v"], "rain": ["rain"], "temperature and humidity": ["temp", "rh"],
          "recent levels": ["lag1", "lag2", "lag3", "lag7", "week", "month"]}
WEATHER = [f for name in ("wind", "rain", "temperature and humidity") for f in GROUPS[name]]
SEASON_DAYS = 15


def ordinary(rows: pd.DataFrame, asked: pd.DataFrame) -> pd.DataFrame:
    """The middle value of each weather input in the asked city within SEASON_DAYS of the asked day of the year."""
    days = rows[["city", "target_date", *WEATHER]].drop_duplicates(["city", "target_date"]).dropna()
    doy = days["target_date"].dt.dayofyear.to_numpy()
    out = []
    for city, day in zip(asked["city"], asked["target_date"].dt.dayofyear):
        apart = np.abs(doy - day)
        near = (days["city"] == city).to_numpy() & (np.minimum(apart, 365 - apart) <= SEASON_DAYS)
        out.append(days.loc[near, WEATHER].median().to_numpy())
    return pd.DataFrame(out, columns=WEATHER, index=asked.index)


def explain(predict, asked: pd.DataFrame, usual: pd.DataFrame) -> pd.DataFrame:
    """`predict` gives the change in logs for a table of rows. Returns one column per group,
    each the part of the log change that group is responsible for."""
    names = list(GROUPS)
    base = asked.copy()
    base[WEATHER] = usual[WEATHER]
    base[GROUPS["recent levels"]] = 0.0
    value = {}
    for size in range(len(names) + 1):
        for chosen in combinations(names, size):
            mixed = base.copy()
            for name in chosen:
                mixed[GROUPS[name]] = asked[GROUPS[name]]
            value[frozenset(chosen)] = np.asarray(predict(mixed))
    n = len(names)
    out = pd.DataFrame(0.0, index=asked.index, columns=names)
    for name in names:
        others = [o for o in names if o != name]
        for size in range(n):
            weight = factorial(size) * factorial(n - size - 1) / factorial(n)
            for chosen in combinations(others, size):
                out[name] += weight * (value[frozenset(chosen) | {name}] - value[frozenset(chosen)])
    return out


def table(fitted, rows: pd.DataFrame, asked: pd.DataFrame) -> list[dict]:
    """The stored form: per forecast, the percent each group adds to or takes off the level."""
    asked = asked.reset_index(drop=True)
    usual = ordinary(rows.reset_index(drop=True), asked)
    parts = explain(lambda r: fitted.models["mid"].predict(r[fitted.features]), asked, usual)
    percent = (np.expm1(parts) * 100).round(0)
    return [{"city": a.city, "parameter": a.parameter,
             "made_from": str(a.date.date()), "date": str(a.target_date.date()),
             "effect_pct": {k: int(v) for k, v in p.items()},
             "wind_kmh": round(float(a.wind), 1), "usual_wind_kmh": round(float(u.wind), 1),
             "rain_mm": round(float(a.rain), 1)}
            for a, u, p in zip(asked.itertuples(), usual.itertuples(), percent.to_dict("records"))
            if not (np.isnan(a.wind) or np.isnan(u.wind))]
