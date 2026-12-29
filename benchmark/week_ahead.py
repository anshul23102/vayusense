"""Predictions for the seven-days-from-today test: up to thirteen days from the archive's end.

Same periods and rules as benchmark.fair_test, for the two halves of the blend that is served.
vayucast.live_correction and benchmark.week_ahead_score read the files.

    python -m benchmark.week_ahead --work DIR --part weather|chronos
"""
from __future__ import annotations

import argparse
from pathlib import Path

import pandas as pd

from benchmark.fair_test import _cached, chronos
from vayucast import backtest, panel, pretrained, run

EVERY = 5


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--work", type=Path, required=True)
    ap.add_argument("--part", choices=["weather", "chronos"], required=True)
    args = ap.parse_args()
    args.work.mkdir(parents=True, exist_ok=True)
    daily, weather = run.load_daily(), run.load_weather()
    recent = daily if args.part == "weather" else daily[daily["date"] >= pretrained.SERIES_FROM]
    rows = panel.build(recent, weather)
    end = rows.loc[rows["target"].notna(), "date"].max().date()
    say = lambda m: print(m, flush=True)
    for period, (start, stop) in {"select": run.SELECT, "test": (run.TEST_START, str(end))}.items():
        if args.part == "weather":
            # as served: the first week has a model of its own, later days one taught on all of them
            walk = lambda some: backtest.walk_forward(some, run.VARIANTS["weather"]["features"], start, stop)
            week = panel.WEEK[-1]
            _cached(args.work / f"{period}_weather.parquet", lambda: pd.concat(
                [walk(rows[rows["h"] <= week]), walk(rows).query("h > @week")], ignore_index=True).rename(
                columns={"mid": "weather", "low": "weather_low", "high": "weather_high"}))
        else:
            asked = rows[(rows["h"] == 1) & (rows["date"] >= start) & (rows["date"] <= stop)
                         & ((rows["date"] - pd.Timestamp(start)).dt.days % EVERY == 0)]
            keys = {k: list(g) for k, g in asked.groupby(["city", "parameter"])["date"]}
            path = args.work / f"{period}_every{EVERY}_chronos_log_weather.parquet"
            if not path.exists():
                _cached(path, lambda: chronos(pretrained.load(), daily, weather, rows, keys, "chronos_log_weather",
                                              True, True, say, horizon=panel.HORIZONS[-1]))
        say(f"{period} {args.part} done")


if __name__ == "__main__":
    main()
