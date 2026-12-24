"""Did a city's air change between two years, or was it the weather?

The same stations in both years, the same calendar days, and a model in logs:

    value = weather + season + which year

The year term is what is left once weather and season are accounted for. It is evidence that
something other than the weather changed (emissions is the usual candidate), not proof of what.
"""
from __future__ import annotations

import numpy as np
import pandas as pd

MIN_STATION_DAYS = 200   # a station must report this many of the compared days in both years
MIN_CITY_DAYS = 200
MIN_STATIONS = 3         # fewer cannot speak for a city: the numbers are shown, no verdict
BLOCK_DAYS = 14          # neighbouring days are alike, so they are resampled together
DRAWS = 500


def _city_series(stations: pd.DataFrame, city: str, parameter: str, years) -> tuple:
    d = stations[(stations["city"] == city) & (stations["parameter"] == parameter)
                 & stations["is_reference"] & (stations["mean"] > 0)]
    d = d.assign(date=pd.to_datetime(d["date"]))
    d = d[d["date"].dt.year.isin(years)]
    if d.empty:
        return None, 0
    # the same stretch of the calendar in both years
    last_day = min(d[d["date"].dt.year == y]["date"].dt.dayofyear.max() for y in years
                   if (d["date"].dt.year == y).any())
    d = d[d["date"].dt.dayofyear <= last_day]
    counts = d.groupby(["station_id", d["date"].dt.year]).size().unstack(fill_value=0)
    if not set(years) <= set(counts.columns):
        return None, 0
    both = counts.index[(counts[list(years)] >= MIN_STATION_DAYS).all(axis=1)]
    d = d[d["station_id"].isin(both)]
    return d.groupby("date", as_index=False)["mean"].median(), len(both)


def _design(d: pd.DataFrame, second_year: int) -> np.ndarray:
    season = 2 * np.pi * d["date"].dt.dayofyear.to_numpy() / 365.25
    wind, temp = d["wind"].to_numpy(), d["temp"].to_numpy()
    return np.column_stack([
        (d["date"].dt.year == second_year).astype(float),          # first: the answer
        np.ones(len(d)), wind, wind ** 2, d["wind_u"], d["wind_v"], temp, temp ** 2, d["rh"],
        np.log1p(d["rain"]), (d["rain"] > 1).astype(float),
        np.sin(season), np.cos(season), np.sin(2 * season), np.cos(2 * season)]).astype(float)


def _solve(x: np.ndarray, y: np.ndarray) -> np.ndarray:
    return np.linalg.lstsq(x, y, rcond=None)[0]


def compare(stations: pd.DataFrame, weather: pd.DataFrame, city: str, parameter: str,
            year_a: int, year_b: int, seed: int = 0) -> dict | None:
    series, n_stations = _city_series(stations, city, parameter, (year_a, year_b))
    if series is None or not n_stations:
        return None
    w = weather[weather["city"] == city].assign(date=lambda f: pd.to_datetime(f["date"]))
    d = series.merge(w, on="date").dropna()
    per_year = d["date"].dt.year.value_counts()
    if min(per_year.get(year_a, 0), per_year.get(year_b, 0)) < MIN_CITY_DAYS:
        return None
    x, y = _design(d, year_b), np.log(d["mean"].to_numpy())
    coefficients = _solve(x, y)
    observed = y[x[:, 0] == 1].mean() - y[x[:, 0] == 0].mean()

    # resample whole calendar blocks, the same ones from both years
    block = (d["date"].dt.dayofyear.to_numpy() - 1) // BLOCK_DAYS
    rows_of = [np.flatnonzero(block == b) for b in np.unique(block)]
    rng = np.random.default_rng(seed)
    draws = []
    for _ in range(DRAWS):
        rows = np.concatenate([rows_of[i] for i in rng.integers(len(rows_of), size=len(rows_of))])
        draws.append(_solve(x[rows], y[rows])[0])
    low, high = np.percentile(draws, [2.5, 97.5])

    percent = lambda change: round(float(np.expm1(change)) * 100, 1)
    unexplained = y - x @ coefficients
    return {
        "city": city, "parameter": parameter, "years": [year_a, year_b],
        "stations": int(n_stations), "days": [int(per_year[year_a]), int(per_year[year_b])],
        "observed_pct": percent(observed), "adjusted_pct": percent(coefficients[0]),
        "weather_pct": percent(observed - coefficients[0]),
        "low_pct": percent(low), "high_pct": percent(high),
        "r2": round(float(1 - unexplained.var() / y.var()), 2),
        "verdict": ("too few stations" if n_stations < MIN_STATIONS else
                    "fell" if high < 0 else "rose" if low > 0 else "no clear change"),
    }
