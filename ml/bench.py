"""Run the Forecast Bench: backtest the methods, pick winners, write artifacts."""
from __future__ import annotations

import json
from datetime import datetime, timezone
from pathlib import Path

import numpy as np
import pandas as pd

from .history import recent
from .backtest import HORIZON, MIN_HISTORY, N_FOLDS, backtest_series
from .forecasters import LOCAL_FORECASTERS
from .transformer_forecaster import UnknownSeriesError, transformer_forecast

ROOT = Path(__file__).resolve().parent.parent
FINAL_HORIZON = 7
METHOD_LABELS = {
    "naive": "Naive persistence",
    "damped_trend": "Damped trend",
    "gbt": "Gradient boosting",
    "transformer": "Transformer (global, multi-city)",
    "weather_model": "Weather-aware gradient boosting",
    "blend": "Weather-aware blend with Chronos-3",
}


def _final_forecast_rows(series: pd.DataFrame, city: str, parameter: str) -> list[dict]:
    # A station can fault into reporting a literal 0.0 for a pollutant for an
    # extended trailing stretch (a dead channel, not real air quality --
    # confirmed live: Kochi's CO channel did this for months while its other
    # pollutants had simply stopped reporting, a narrower pattern than the
    # broader same-day all-pollutants-zero fault already filtered out of
    # data/processed/daily_city.parquet upstream). Truncate to the last
    # genuine reading before computing the date anchor, residual band, or
    # handing the series to any forecaster -- otherwise every one of them
    # anchors on the fault value instead of the real trend.
    nonzero = series[series["mean"] > 0]
    if not nonzero.empty:
        series = series.loc[:nonzero.index[-1]]
    last_date = pd.to_datetime(series["date"]).iloc[-1]
    recent = series.tail(21)
    last_roll = float(series["roll7"].iloc[-1])
    residual_std = float((recent["mean"] - recent["roll7"]).std())
    if not np.isfinite(residual_std):
        residual_std = 0.0
    residual_std = max(residual_std, last_roll * 0.05)
    rows = []
    forecasters = {**LOCAL_FORECASTERS, "transformer": transformer_forecast}
    for name, fn in forecasters.items():
        try:
            values = fn(series, FINAL_HORIZON)
        except (UnknownSeriesError, FileNotFoundError):
            # Series outside the trained model's vocabulary/history, or no
            # trained model artifact present in this environment yet -- skip
            # this method for this series.
            continue
        for t, v in enumerate(values, start=1):
            band = residual_std * (1 + 0.25 * t)
            rows.append({
                "city": city, "parameter": parameter, "method": name,
                "date": str((last_date + pd.Timedelta(days=t)).date()),
                "value": round(float(v), 1),
                "low": round(max(0.0, float(v) - band), 1),
                "high": round(float(v) + band, 1),
            })
    return rows


def run_bench(daily: pd.DataFrame,
              extra: dict | None = None) -> tuple[dict, pd.DataFrame]:
    """`extra` is the weather model, computed outside: its scores on the same held-out days and
    its forecasts, and the same for its blend under "blend" (see vayucast/serve.py)."""
    outside = {}
    if extra:
        outside["weather_model"] = extra
        if extra.get("blend"):
            outside["blend"] = extra["blend"]
    daily = daily.copy()
    daily["date"] = pd.to_datetime(daily["date"])
    series_out, forecast_rows = [], []
    for (city, parameter), grp in daily.groupby(["city", "parameter"]):
        grp = grp.sort_values("date").reset_index(drop=True)
        # Truncate trailing sensor-fault zeros (see _final_forecast_rows)
        # before backtesting too, not just before generating the final
        # forecast -- otherwise the backtest that picks the winning method
        # is scored against dead-channel data while the served forecast
        # isn't, which could pick a winner for the wrong reason.
        nonzero = grp[grp["mean"] > 0]
        if not nonzero.empty:
            grp = grp.loc[:nonzero.index[-1]]
        if len(grp) < MIN_HISTORY:
            continue
        scores = backtest_series(grp, LOCAL_FORECASTERS)
        try:
            transformer_scores = backtest_series(grp, {"transformer": transformer_forecast})
            scores["transformer"] = transformer_scores["transformer"]
        except (UnknownSeriesError, FileNotFoundError):
            # Series outside the trained model's vocabulary/history, or no
            # trained model artifact present in this environment yet -- the
            # transformer is simply absent from this series' comparison.
            pass
        for name, model in outside.items():
            if (city, parameter) in model["scores"]:
                scores[name] = model["scores"][(city, parameter)]
        series_out.append({
            "city": city, "parameter": parameter,
            "winner": min(scores, key=scores.get),
            "mae": {k: round(v, 2) for k, v in scores.items()},
        })
        forecast_rows += _final_forecast_rows(grp, city, parameter)
        for model in outside.values():
            f = model["forecasts"]
            forecast_rows += f[(f["city"] == city) & (f["parameter"] == parameter)].to_dict("records")
    bench = {
        "generated_at": datetime.now(timezone.utc).isoformat(),
        "fold_scheme": {
            "n_folds": N_FOLDS, "horizon_days": HORIZON, "min_history_days": MIN_HISTORY,
            "note": "identical rolling-origin folds for naive/damped_trend/gbt/transformer/weather_model/blend",
        },
        "methods": METHOD_LABELS,
        "excluded_methods": {},
        "series": series_out,
    }
    return bench, pd.DataFrame(forecast_rows)


def _weather_model(archive: pd.DataFrame) -> dict | None:
    """The weather-aware model, if its weather has been fetched (`python -m vayucast.weather`)."""
    from vayucast import pretrained, run, serve, weather

    if not any((weather.STORE / "forecast_runs").glob("*.parquet")):
        print("no weather data: the weather model is left out")
        return None
    return serve.build(archive[["city", "parameter", "date", "mean"]], run.load_weather(),
                       second=pretrained.second_model())


def _record(archive: pd.DataFrame, forecasts: pd.DataFrame) -> None:
    """Adds these forecasts to the track record and fills in the days measured since."""
    from agents import nowcast
    from vayucast import ledger

    path = ROOT / ledger.LEDGER
    before = pd.read_parquet(path) if path.exists() else None
    # the last stored days are spare, for when the archive runs later still: nobody is shown them
    forecasts = forecasts[pd.to_datetime(forecasts["date"]) <= pd.Timestamp.now("Asia/Kolkata").tz_localize(None)
                          + pd.Timedelta(days=nowcast.shown_days())]
    ledger.update(before, forecasts, archive).to_parquet(path, index=False)


def main() -> None:
    archive = pd.read_parquet(ROOT / "data" / "processed" / "daily_city.parquet")
    daily = recent(archive)
    extra = _weather_model(archive)
    bench, forecasts = run_bench(daily, extra=extra)
    (ROOT / "benchmark" / "forecast_bench.json").write_text(json.dumps(bench, indent=1))
    forecasts.to_parquet(ROOT / "data" / "processed" / "forecasts.parquet", index=False)
    if extra:
        (ROOT / "benchmark" / "forecast_drivers.json").write_text(json.dumps(extra["drivers"], indent=0))
        _record(archive, forecasts)
    print(f"bench: {len(bench['series'])} series, {len(forecasts)} forecast rows, "
          f"weather model={'in' if extra else 'absent'}")


if __name__ == "__main__":
    main()
