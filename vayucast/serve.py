"""What the Forecast Bench needs from the weather-aware model.

A score on the same held-out days as every other method, and seven days ahead with a range.
"""
from __future__ import annotations

import numpy as np
import pandas as pd

from ml.backtest import HORIZON, N_FOLDS, make_folds, mae
from vayucast import model, panel

METHOD = "weather_model"
FEATURES = panel.HISTORY + panel.CALENDAR + panel.WEATHER
# series whose scored days start before this many days ago are too sparse to score fairly
RECENT_DAYS = 30


def _series(daily: pd.DataFrame):
    for key, g in daily.groupby(["city", "parameter"]):
        g = g.sort_values("date").reset_index(drop=True)
        nonzero = g[g["mean"] > 0]
        if not nonzero.empty:
            yield key, g.loc[:nonzero.index[-1]]


def build(daily: pd.DataFrame, weather: pd.DataFrame, fit=model.fit) -> dict:
    daily = daily.assign(date=pd.to_datetime(daily["date"]))
    rows = panel.build(daily, weather)
    rows = rows.set_index(["city", "parameter", "date", "h"], drop=False).sort_index()
    cutoff = daily["date"].max() - pd.Timedelta(days=RECENT_DAYS)
    # one model for the scored days, taught nothing later than the cutoff
    held_out = fit(rows[rows["target_date"] < cutoff], FEATURES)
    full = fit(rows, FEATURES)

    scores, forecasts = {}, []
    for (city, parameter), g in _series(daily):
        if len(g) >= N_FOLDS * HORIZON + 1:
            score = _score(held_out, rows, city, parameter, g, cutoff)
            if score is not None:
                scores[(city, parameter)] = score
        last = g["date"].iloc[-1]
        keys = [(city, parameter, last, h) for h in panel.HORIZONS]
        if not all(k in rows.index for k in keys):
            continue
        ahead = rows.loc[keys]
        out = full.predict(ahead)
        for date, low, mid, high in zip(ahead["target_date"], out["low"], out["mid"], out["high"]):
            forecasts.append({"city": city, "parameter": parameter, "method": METHOD,
                              "date": str(date.date()), "value": round(float(mid), 1),
                              "low": round(float(low), 1), "high": round(float(high), 1)})
    return {"scores": scores, "forecasts": pd.DataFrame(forecasts)}


def _score(fitted, rows, city, parameter, g, cutoff) -> float | None:
    errors = []
    for start, end in make_folds(len(g)):
        issued = g["date"].iloc[start - 1]
        if issued < cutoff:
            return None
        test = g.iloc[start:end]
        keys = [(city, parameter, issued, (d - issued).days) for d in test["date"]]
        if not all(k in rows.index for k in keys):
            return None
        predicted = fitted.predict(rows.loc[keys])["mid"].to_numpy()
        errors.append(mae(predicted, test["mean"].to_numpy(dtype=float)))
    return float(np.mean(errors))
