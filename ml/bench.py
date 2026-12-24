"""Run the Forecast Bench: backtest local methods, merge BigQuery ARIMA_PLUS
results if ml/bq_results.json exists, pick winners, write artifacts."""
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
    "arima_plus": "BigQuery ML ARIMA_PLUS",
    "transformer": "Transformer (global, multi-city)",
    "weather_model": "Weather-aware gradient boosting",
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
            # this method for this series, the same way arima_plus is
            # already skipped when it has no current forecast row (see the
            # comment on bq["forecasts"] below).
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


BQ_MAX_LAG_DAYS = 7


def _bq_is_current(daily: pd.DataFrame, bq: dict | None) -> bool:
    """ARIMA_PLUS scores come from a one-off BigQuery run on data up to some day. A score
    measured on a different period is NOT comparable with the local methods, which are
    re-scored on the archive's latest window every run (a November backtest through
    Diwali smog is far more volatile than a July one; comparing them made ARIMA_PLUS
    "win" 104 series on a calm-window score). It only takes part when that run saw
    (almost) the archive's current last day."""
    if not bq or not bq.get("forecasts"):
        return False
    first = min(pd.to_datetime(f["date"]) for f in bq["forecasts"])
    return (daily["date"].max() - (first - pd.Timedelta(days=1))).days <= BQ_MAX_LAG_DAYS


def run_bench(daily: pd.DataFrame, bq: dict | None,
              extra: dict | None = None) -> tuple[dict, pd.DataFrame]:
    """`extra` is a method computed outside: its scores on the same held-out days and its
    forecasts (see vayucast/serve.py)."""
    daily = daily.copy()
    daily["date"] = pd.to_datetime(daily["date"])
    bq_used = bq if _bq_is_current(daily, bq) else None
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
        if bq_used:
            match = next((s for s in bq_used["series"]
                          if s["city"] == city and s["parameter"] == parameter), None)
            if match:
                scores["arima_plus"] = float(match["mae"])
        try:
            transformer_scores = backtest_series(grp, {"transformer": transformer_forecast})
            scores["transformer"] = transformer_scores["transformer"]
        except (UnknownSeriesError, FileNotFoundError):
            # Series outside the trained model's vocabulary/history, or no
            # trained model artifact present in this environment yet -- the
            # transformer is simply absent from this series' comparison,
            # the same way arima_plus is absent without a bq_results.json
            # match.
            pass
        if extra and (city, parameter) in extra["scores"]:
            scores["weather_model"] = extra["scores"][(city, parameter)]
        series_out.append({
            "city": city, "parameter": parameter,
            "winner": min(scores, key=scores.get),
            "mae": {k: round(v, 2) for k, v in scores.items()},
        })
        forecast_rows += _final_forecast_rows(grp, city, parameter)
        if extra:
            f = extra["forecasts"]
            forecast_rows += f[(f["city"] == city) & (f["parameter"] == parameter)].to_dict("records")
    # bq["series"]' MAE is reused above for scoring/winner-selection -- a
    # historical backtest error doesn't go stale. bq["forecasts"] is NOT
    # reused, deliberately: those rows are dated relative to whenever
    # ml/bq_arima.py last ran real BigQuery training, and unlike the local
    # methods (recomputed fresh, from the current series, every time this
    # runs) there's no cheap way to "refresh" an ARIMA_PLUS prediction
    # without retraining. Re-dating old rows to look current would present a
    # stale value as if it were a live forecast. When arima_plus wins a
    # series' backtest but has no current forecast row, get_forecast()
    # already falls back to the damped-trend method -- see agents/tools.py.
    bench = {
        "generated_at": datetime.now(timezone.utc).isoformat(),
        "fold_scheme": {
            "n_folds": N_FOLDS, "horizon_days": HORIZON, "min_history_days": MIN_HISTORY,
            "note": ("identical rolling-origin folds for naive/damped_trend/gbt/transformer/weather_model"
                     + ("; arima_plus scored on a single 24-day holdout" if bq_used else "")),
        },
        "methods": METHOD_LABELS,
        "excluded_methods": ({} if bq_used or not bq else {"arima_plus": (
            "its BigQuery run is too old to compare with the current backtest window")}),
        "series": series_out,
    }
    return bench, pd.DataFrame(forecast_rows)


def _weather_model(archive: pd.DataFrame) -> dict | None:
    """The weather-aware model, if its weather has been fetched (`python -m vayucast.weather`)."""
    from vayucast import run, serve, weather

    if not any((weather.STORE / "forecast_runs").glob("*.parquet")):
        print("no weather data: the weather model is left out")
        return None
    return serve.build(archive[["city", "parameter", "date", "mean"]], run.load_weather())


def main() -> None:
    archive = pd.read_parquet(ROOT / "data" / "processed" / "daily_city.parquet")
    daily = recent(archive)
    extra = _weather_model(archive)
    bq_path = ROOT / "ml" / "bq_results.json"
    bq = json.loads(bq_path.read_text()) if bq_path.exists() else None
    bench, forecasts = run_bench(daily, bq, extra=extra)
    (ROOT / "benchmark" / "forecast_bench.json").write_text(json.dumps(bench, indent=1))
    forecasts.to_parquet(ROOT / "data" / "processed" / "forecasts.parquet", index=False)
    print(f"bench: {len(bench['series'])} series, {len(forecasts)} forecast rows, "
          f"bq={'merged' if _bq_is_current(daily.assign(date=pd.to_datetime(daily['date'])), bq) else ('excluded (stale)' if bq else 'absent')}")


if __name__ == "__main__":
    main()
