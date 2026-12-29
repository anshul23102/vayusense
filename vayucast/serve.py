"""What the Forecast Bench needs from the weather-aware model, alone and blended.

A score on the same held-out days as every other method, and the days ahead with a range.
"""
from __future__ import annotations

import numpy as np
import pandas as pd

from ml.backtest import HORIZON, N_FOLDS, make_folds, mae
from vayucast import drivers, model, panel

METHOD = "weather_model"
BLEND = "blend"
FEATURES = panel.HISTORY + panel.CALENDAR + panel.WEATHER
# series whose scored days start before this many days ago are too sparse to score fairly
RECENT_DAYS = 30


def _series(daily: pd.DataFrame):
    for key, g in daily.groupby(["city", "parameter"]):
        g = g.sort_values("date").reset_index(drop=True)
        nonzero = g[g["mean"] > 0]
        if not nonzero.empty:
            yield key, g.loc[:nonzero.index[-1]]


def build(daily: pd.DataFrame, weather: pd.DataFrame, fit=model.fit, second=None) -> dict:
    """`second` maps (daily, weather, rows, keys) to {key: 13 days by (low, mid, high)}; with it,
    "blend" holds the scores and forecasts of the two models averaged."""
    daily = daily.assign(date=pd.to_datetime(daily["date"]))
    rows = panel.build(daily, weather)
    rows = rows.set_index(["city", "parameter", "date", "h"], drop=False).sort_index()
    cutoff = daily["date"].max() - pd.Timedelta(days=RECENT_DAYS)
    # one model for the scored days, taught nothing later than the cutoff
    week = rows["h"].isin(panel.WEEK)
    held_out = fit(rows[week & (rows["target_date"] < cutoff)], FEATURES)
    # one model for all thirteen days made the first ones worse, so the first week keeps its own
    parts = [(panel.WEEK, fit(rows[week], FEATURES)), (panel.HORIZONS[len(panel.WEEK):], fit(rows, FEATURES))]

    folds, ahead = {}, {}
    for (city, parameter), g in _series(daily):
        if len(g) >= N_FOLDS * HORIZON + 1:
            tested = _folds(held_out, rows, city, parameter, g, cutoff)
            if tested is not None:
                folds[(city, parameter)] = tested
        last = g["date"].iloc[-1]
        keys = [(city, parameter, last, h) for h in panel.HORIZONS]
        if all(k in rows.index for k in keys):
            found = rows.loc[keys]
            ahead[(city, parameter, last)] = (
                found["target_date"],
                np.concatenate([fitted.predict(found[found["h"].isin(some)])[["low", "mid", "high"]].to_numpy()
                                for some, fitted in parts]))

    out = {"scores": {s: float(np.mean([mae(p, actual) for _, _, p, actual in tested]))
                      for s, tested in folds.items()},
           "forecasts": _table(METHOD, ahead), "blend": None,
           "drivers": [r for some, fitted in parts if ahead and hasattr(fitted, "models")
                       for r in drivers.table(fitted, rows, rows.loc[[(*k, h) for k in ahead for h in some]])]}
    if second is None:
        return out

    asked = {(*s, issued) for s, tested in folds.items() for issued, *_ in tested} | set(ahead)
    other = second(daily, weather, rows, sorted(asked))
    average = lambda key, h, ours: (ours + other[key][h]) / 2
    out["blend"] = {
        "scores": {s: float(np.mean([
            mae(average((*s, issued), (np.array(h) - 1, 1), p), actual)
            for issued, h, p, actual in tested])) for s, tested in folds.items()},
        "forecasts": _table(BLEND, {k: (dates, average(k, slice(None), values))
                                    for k, (dates, values) in ahead.items()})}
    return out


def _table(method: str, ahead: dict) -> pd.DataFrame:
    return pd.DataFrame([
        {"city": city, "parameter": parameter, "method": method, "date": str(date.date()),
         "value": round(float(mid), 1), "low": round(float(low), 1), "high": round(float(high), 1)}
        for (city, parameter, _), (dates, values) in ahead.items()
        for date, (low, mid, high) in zip(dates, values)])


def _folds(fitted, rows, city, parameter, g, cutoff) -> list | None:
    """(issue day, days ahead, predicted, actual) for each held-out window."""
    out = []
    for start, end in make_folds(len(g)):
        issued = g["date"].iloc[start - 1]
        if issued < cutoff:
            return None
        test = g.iloc[start:end]
        horizons = [(d - issued).days for d in test["date"]]
        keys = [(city, parameter, issued, h) for h in horizons]
        if not all(k in rows.index for k in keys):
            return None
        out.append((issued, horizons, fitted.predict(rows.loc[keys])["mid"].to_numpy(),
                    test["mean"].to_numpy(dtype=float)))
    return out
