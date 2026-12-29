"""Chronos-3 mini, a pretrained forecasting model, given the same weather as our own.

It is not trained here: it reads a series' last half year and the weather forecast, and
continues it. Averaged with the weather-aware model it had a lower error than either alone in
a year-long test (`python -m benchmark.fair_test`). It runs only when forecasts are rebuilt;
the web app reads the stored result.
"""
from __future__ import annotations

import numpy as np
import pandas as pd

from vayucast import panel

MODEL = "amazon/chronos-3-mini"
REVISION = "beab35ff4ac40b6a0c1c814cc2911c87af64cc2f"
SERIES_FROM = "2025-01-01"   # the archive has almost nothing for 2023 and 2024
CONTEXT_DAYS = 180           # longer histories halve the speed on a laptop
HORIZON = panel.HORIZONS[-1]
QUANTILES = [0.1, 0.5, 0.9]
CHUNK = 2000


def _series(daily: pd.DataFrame) -> dict:
    out = {}
    for key, g in daily.groupby(["city", "parameter"]):
        values = g.assign(date=pd.to_datetime(g["date"])).set_index("date")["mean"].sort_index()
        values = values[values.index >= SERIES_FROM]
        if len(values):
            out[key] = values.where(values > 0).asfreq("D")
    return out


def inputs(daily, weather, rows, keys, log: bool = True, use_weather: bool = True,
           context_days: int = CONTEXT_DAYS, horizon: int = HORIZON) -> list[dict]:
    """One input per (city, parameter, issue day), holding only what was known that day."""
    series = _series(daily)
    weather = weather.assign(date=pd.to_datetime(weather["date"]))
    # past days: what had been forecast one day before, so it was known by the issue day
    past = {city: g.drop_duplicates("date").set_index("date")[panel.WEATHER].sort_index()
            for city, g in weather[weather["lead"] == 1].groupby("city")}
    ahead = (rows.reset_index(drop=True).set_index(["city", "parameter", "date", "h"])[panel.WEATHER]
             .sort_index() if use_weather else None)
    items = []
    for city, parameter, issued in keys:
        values = series[(city, parameter)].loc[:issued].iloc[-context_days:]
        target = values.to_numpy(dtype=float)
        item = {"target": np.log1p(target) if log else target}
        if use_weather:
            before = past[city].reindex(values.index).ffill().bfill().fillna(0)
            after = (ahead.loc[(city, parameter, issued)].reindex(range(1, horizon + 1))
                     .ffill().bfill().fillna(0))
            item["past_covariates"] = {n: before[n].to_numpy(dtype=float) for n in panel.WEATHER}
            item["future_covariates"] = {n: after[n].to_numpy(dtype=float) for n in panel.WEATHER}
        items.append(item)
    return items


def load():
    from chronos import Chronos3Pipeline

    return Chronos3Pipeline.from_pretrained(MODEL, revision=REVISION, device_map="cpu")


def predict(pipeline, daily, weather, rows, keys, log: bool = True, use_weather: bool = True,
            say=lambda message: None, horizon: int = HORIZON) -> dict:
    """{key: days by (low, mid, high)} for each (city, parameter, issue day)."""
    out = {}
    keys = list(keys)
    for at in range(0, len(keys), CHUNK):
        chunk = keys[at:at + CHUNK]
        # by default Chronos shares information across a batch, which would let forecasts
        # issued later inform earlier ones
        quantiles, _ = pipeline.predict_quantiles(
            inputs(daily, weather, rows, chunk, log, use_weather, horizon=horizon), prediction_length=horizon,
            quantile_levels=QUANTILES, cross_learning=False, batch_size=256,
            symmetric_averaging=False)
        for key, q in zip(chunk, quantiles):
            values = np.asarray(q, dtype=float).reshape(horizon, len(QUANTILES))
            out[key] = np.clip(np.expm1(values) if log else values, 0, None)
        say(f"{min(at + CHUNK, len(keys))}/{len(keys)} forecasts")
    return out


def second_model(say=print):
    """What `serve.build` averages with the weather-aware model."""
    def forecasts(daily, weather, rows, keys):
        return predict(load(), daily, weather, rows, keys, say=lambda m: say(f"Chronos: {m}"))
    return forecasts
