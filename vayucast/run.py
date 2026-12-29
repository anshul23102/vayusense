"""Run the forecasting experiment.

    python -m vayucast.run select     choose the variant on June to November 2025
    python -m vayucast.run test       score the chosen variant on the year after
"""
from __future__ import annotations

import json
import sys
from pathlib import Path

import pandas as pd

from vayucast import backtest, fires, panel, weather

DAILY = Path("data/processed/daily_city.parquet")
REPORT = Path("benchmark/weather_forecast.json")
SELECT = ("2025-06-01", "2025-11-30")
TEST_START = "2025-12-01"
BASE = panel.HISTORY + panel.CALENDAR
VARIANTS = {
    "history_only": {"features": BASE},
    "weather": {"features": BASE + panel.WEATHER},
    "weather_recent_only": {"features": BASE + panel.WEATHER, "since": "2025-01-01"},
    "weather_and_fires": {"features": BASE + panel.WEATHER + panel.FIRES},
}


def load_daily() -> pd.DataFrame:
    d = pd.read_parquet(DAILY, columns=["city", "parameter", "date", "mean"])
    d["date"] = pd.to_datetime(d["date"])
    return d


def load_weather(store: Path = weather.STORE) -> pd.DataFrame:
    files = sorted((store / "reanalysis").glob("*.parquet")) + \
        sorted((store / "forecast_runs").glob("*.parquet")) + \
        sorted((store / "forecast_latest").glob("*.parquet"))
    w = pd.concat([pd.read_parquet(f) for f in files], ignore_index=True)
    return w.drop_duplicates(["city", "date", "lead"], keep="last")


def rows() -> pd.DataFrame:
    fire_days = fires.city_features(fires.load(), fires.centres())
    return panel.build(load_daily(), load_weather(), fires=fire_days, horizons=panel.WEEK)


def with_cams(scored: pd.DataFrame, daily: pd.DataFrame, cams: pd.DataFrame) -> pd.DataFrame:
    """CAMS for the target day, as published and scaled by its last 30 days of error.

    The CAMS values are the best estimate made near that day, not a forecast issued ahead of
    it, so this comparison favours CAMS.
    """
    keys = ["city", "parameter", "date"]
    both = daily.merge(cams, on=keys).sort_values("date")
    both = both[both["mean"] > 0]
    ratios = []
    for _, g in both.groupby(["city", "parameter"], sort=False):
        sums = g.set_index("date")[["mean", "cams"]].rolling("30D", min_periods=10).sum()
        ratios.append(g[keys].assign(ratio=(sums["mean"] / sums["cams"]).to_numpy()))
    out = scored.merge(pd.concat(ratios, ignore_index=True), on=keys, how="left")
    target = cams.rename(columns={"date": "target_date", "cams": "cams_raw"})
    out = out.merge(target, on=["city", "parameter", "target_date"], how="left")
    out["cams_corrected"] = out["cams_raw"] * out.pop("ratio")
    return out


def _score(panel_rows: pd.DataFrame, name: str, start: str, end) -> pd.DataFrame:
    spec = VARIANTS[name]
    data = panel_rows
    if "since" in spec:
        data = data[data["date"] >= spec["since"]]
    return backtest.walk_forward(data, spec["features"], start, str(end))


def select() -> None:
    data = rows()
    result = {}
    for name in VARIANTS:
        scored = _score(data, name, *SELECT)
        by = backtest.summarise(scored, by=["parameter"])
        result[name] = {"mean_skill": float(by["skill"].mean()),
                        "by_parameter": by.round(3).to_dict("records")}
        print(name, round(result[name]["mean_skill"], 4), flush=True)
    _save("selection", {"period": SELECT, "variants": result,
                        "chosen": max(result, key=lambda k: result[k]["mean_skill"])})


def test() -> None:
    report = json.loads(REPORT.read_text())
    name = report["selection"]["chosen"]
    if "fires" in name:
        # there are no fire files for the current year, so it cannot be served
        name = "weather"
    data = rows()
    end = data.loc[data["target"].notna(), "date"].max()
    scored = _score(data, name, TEST_START, end.date())
    cams_files = sorted((weather.STORE / "cams").glob("*.parquet"))
    cams = pd.concat([pd.read_parquet(f) for f in cams_files], ignore_index=True)
    scored = with_cams(scored, load_daily(), cams)
    scored.to_parquet(weather.STORE / "test_predictions.parquet", index=False)
    same = scored.dropna(subset=["cams_corrected"])
    against_cams = {
        label: {p: float((g[column] - g["actual"]).abs().mean())
                for p, g in same.groupby("parameter")}
        for label, column in [("model", "mid"), ("persistence", "today_value"),
                              ("cams_raw", "cams_raw"), ("cams_corrected", "cams_corrected")]}
    table = lambda by: backtest.summarise(scored, by=by).round(3).to_dict("records")
    _save("test", {"variant": name, "period": [TEST_START, str(end.date())],
                   "overall_by_parameter": table(["parameter"]),
                   "by_horizon": table(["h"]),
                   "by_parameter_and_horizon": table(["parameter", "h"]),
                   "same_days_as_cams_mae": against_cams})
    print(backtest.summarise(scored, by=["parameter"]).round(3).to_string(index=False))


def _save(key: str, value: dict) -> None:
    report = json.loads(REPORT.read_text()) if REPORT.exists() else {}
    report[key] = value
    REPORT.write_text(json.dumps(report, indent=1))


if __name__ == "__main__":
    {"select": select, "test": test}[sys.argv[1]]()
