"""A stricter comparison of forecasting methods, seven days ahead.

Settings and winners are chosen on June to November 2025 and scored on December 2025 onwards,
on the same series, issue days and horizons for every method. Each month is predicted by
models that saw nothing from that month on. Nothing under data/ or benchmark/*.json is written.

    python -m benchmark.fair_test --work DIR [--every N]

The repository's Transformer is left out: its weights were trained on data that includes the
test period, so it cannot be scored honestly on it.
"""
from __future__ import annotations

import argparse
import json
import math
from pathlib import Path

import numpy as np
import pandas as pd

from vayucast import backtest, panel, pretrained, run
from vayucast.pretrained import SERIES_FROM

KEYS = ["city", "parameter", "date", "h"]
NEAR_KM = 300
HORIZON = panel.WEEK[-1]          # counted from the archive's last day


# ---------- shared pieces ----------

def nearby(km: float = NEAR_KM) -> dict:
    from vayudata.cities import CITY_QUERIES

    where = {c: tuple(map(math.radians, map(float, q["coordinates"].split(","))))
             for c, q in CITY_QUERIES.items()}

    def distance(a, b):
        (p1, l1), (p2, l2) = where[a], where[b]
        h = (math.sin((p2 - p1) / 2) ** 2
             + math.cos(p1) * math.cos(p2) * math.sin((l2 - l1) / 2) ** 2)
        return 12742 * math.asin(math.sqrt(h))

    return {a: [b for b in where if b != a and distance(a, b) <= km] for a in where}


def add_neighbours(rows: pd.DataFrame, near: dict) -> pd.DataFrame:
    """`region`: how much higher or lower the cities around are on the issue day."""
    today = rows[["city", "parameter", "date", "today"]].drop_duplicates(
        ["city", "parameter", "date"])
    pairs = pd.DataFrame([(a, b) for a, others in near.items() for b in others],
                         columns=["city", "other"])
    around = (pairs.merge(today.rename(columns={"city": "other", "today": "there"}), on="other")
              .groupby(["city", "parameter", "date"], as_index=False)["there"].mean())
    out = rows.merge(around, on=["city", "parameter", "date"], how="left")
    out["region"] = out.pop("there") - out["today"]
    return out


def best_weight(select: pd.DataFrame, a: str, b: str) -> float:
    """Share of `a` in a blend with `b` that did best on the selection period."""
    def error(w):
        miss = (w * select[a] + (1 - w) * select[b] - select["actual"]).abs()
        by = select.assign(miss=miss).groupby("parameter")[["miss", "actual"]].mean()
        return float((by["miss"] / by["actual"]).mean())
    return min((0.0, 0.25, 0.5, 0.75, 1.0), key=error)


def per_series_choice(select: pd.DataFrame, test: pd.DataFrame, names: list[str]) -> np.ndarray:
    """What the app does: each series gets whichever method did best on it before."""
    keys = ["city", "parameter"]
    errors = pd.DataFrame({n: (select[n] - select["actual"]).abs() for n in names})
    winner = errors.groupby([select[k] for k in keys]).mean().idxmin(axis=1)
    index = pd.MultiIndex.from_frame(test[keys])
    chosen = winner.reindex(index).fillna(names[0]).to_numpy()
    values = test[names].to_numpy()
    return values[np.arange(len(test)), [names.index(c) for c in chosen]]


# ---------- the methods ----------

def weather_model(rows, start, end, extra=()) -> pd.DataFrame:
    features = run.VARIANTS["weather"]["features"] + list(extra)
    return backtest.walk_forward(rows, features, start, end)


def damped(daily, keys) -> pd.DataFrame:
    from ml.forecasters import damped_trend_forecast

    out = []
    for (city, parameter), g in daily.groupby(["city", "parameter"]):
        g = g[(g["date"] >= SERIES_FROM)].sort_values("date").reset_index(drop=True)
        g["roll7"] = g["mean"].rolling(7, min_periods=1).mean()
        position = {d: i for i, d in enumerate(g["date"])}
        for issued in keys.get((city, parameter), []):
            i = position[issued]
            if i < 8:
                continue
            values = damped_trend_forecast(g.iloc[:i + 1], HORIZON)
            out += [(city, parameter, issued, h, v) for h, v in enumerate(values, 1)]
    return pd.DataFrame(out, columns=KEYS + ["damped"])


def per_series_gbt(daily, keys) -> pd.DataFrame:
    """The app's per-series model, refitted each month."""
    from sklearn.ensemble import HistGradientBoostingRegressor

    from ml.features import FEATURES, make_training_frame, next_day_features

    out = []
    for (city, parameter), g in daily.groupby(["city", "parameter"]):
        g = g[(g["date"] >= SERIES_FROM)].sort_values("date").reset_index(drop=True)
        issued = pd.DatetimeIndex(keys.get((city, parameter), []))
        position = {d: i for i, d in enumerate(g["date"])}
        for month, days in pd.Series(issued, index=issued).groupby(issued.to_period("M")):
            train = g[g["date"] < month.start_time]
            if len(train) < 60:
                continue
            frame = make_training_frame(train["date"], train["mean"].to_numpy(dtype=float))
            model = HistGradientBoostingRegressor(max_iter=200, random_state=0)
            model.fit(frame[FEATURES], frame["y"])
            paths = [(d, g["date"].iloc[:position[d] + 1].reset_index(drop=True),
                      g["mean"].iloc[:position[d] + 1].to_numpy(dtype=float)) for d in days]
            for h in range(1, HORIZON + 1):
                steps = [next_day_features(dates, values) for _, dates, values in paths]
                predicted = model.predict(pd.concat([x for x, _ in steps])[FEATURES])
                for n, ((day, dates, values), (_, after), p) in enumerate(
                        zip(paths, steps, np.maximum(predicted, 0))):
                    out.append((city, parameter, day, h, float(p)))
                    paths[n] = (day, pd.concat([dates, pd.Series([after])], ignore_index=True),
                                np.append(values, p))
    return pd.DataFrame(out, columns=KEYS + ["series_gbt"])


def chronos(pipeline, daily, weather, rows, keys, name, log, use_weather, say=print, horizon=HORIZON):
    flat = [(c, p, d) for (c, p), days in keys.items() for d in days]
    predicted = pretrained.predict(pipeline, daily, weather, rows, flat, log, use_weather,
                                   say=lambda m: say(f"{name}: {m}"), horizon=horizon)
    values = np.stack([predicted[k] for k in flat])
    base = pd.DataFrame(flat, columns=KEYS[:3]).loc[lambda f: f.index.repeat(horizon)]
    return base.assign(**{
        "h": np.tile(np.arange(1, horizon + 1), len(flat)), name: values[..., 1].ravel(),
        f"{name}_low": values[..., 0].ravel(), f"{name}_high": values[..., 2].ravel()})


# ---------- scoring ----------

def score(frame: pd.DataFrame, names: list[str]) -> dict:
    """Skill: the share of the "tomorrow equals today" error removed, averaged over pollutants."""
    truth = (frame["today_value"] - frame["actual"]).abs()
    month = frame["date"].dt.to_period("M").astype(str)
    out = {}
    for name in names:
        miss = (frame[name] - frame["actual"]).abs()
        both = frame[["parameter", "h"]].assign(miss=miss, same=truth, month=month)

        def skill(by):
            t = both.groupby(by + ["parameter"])[["miss", "same"]].mean()
            s = 1 - t["miss"] / t["same"]
            return s.groupby(level=by).mean() if by else s

        out[name] = {
            "skill": float(skill([]).mean()),
            "by_horizon": {int(k): round(float(v), 4) for k, v in skill(["h"]).items()},
            "by_parameter": {k: round(float(v), 4) for k, v in skill([]).items()},
            "by_month": {k: round(float(v), 4) for k, v in skill(["month"]).items()},
        }
        if f"{name}_low" in frame:
            inside = ((frame["actual"] >= frame[f"{name}_low"] - 1e-9)
                      & (frame["actual"] <= frame[f"{name}_high"] + 1e-9))
            out[name]["coverage_of_80pct_range"] = float(inside.mean())
    return out


# ---------- the run ----------

def _cached(path: Path, make) -> pd.DataFrame:
    if not path.exists():
        make().to_parquet(path, index=False)
    return pd.read_parquet(path)


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--work", type=Path, required=True)
    ap.add_argument("--every", type=int, default=1, help="use every Nth issue day")
    args = ap.parse_args()
    work = args.work
    work.mkdir(parents=True, exist_ok=True)

    def say(message):
        print(message, flush=True)

    daily, weather = run.load_daily(), run.load_weather()
    rows = panel.build(daily, weather, horizons=panel.WEEK)
    near_rows = add_neighbours(rows, nearby())
    end = rows.loc[rows["target"].notna(), "date"].max()
    periods = {"select": run.SELECT, "test": (run.TEST_START, str(end.date()))}

    pipeline = None
    frames = {}
    for period, (start, stop) in periods.items():
        base = _cached(work / f"{period}_weather.parquet", lambda: weather_model(
            rows, start, stop).rename(columns={"mid": "weather", "low": "weather_low",
                                               "high": "weather_high"}))
        say(f"{period}: weather model done")
        base = base[(base["date"] - pd.Timestamp(start)).dt.days % args.every == 0]
        # series that exist only before the modern part of the archive cannot be compared
        base = base[base["date"] >= SERIES_FROM]
        keys = {k: list(g.drop_duplicates()) for k, g in base.groupby(["city", "parameter"])["date"]}
        tag = f"{period}_every{args.every}"

        parts = [_cached(work / f"{tag}_neighbours.parquet", lambda: weather_model(
            near_rows, start, stop, ["region"])[KEYS + ["mid"]].rename(columns={"mid": "neighbours"}))]
        say(f"{period}: weather model with nearby cities done")
        parts.append(_cached(work / f"{tag}_damped.parquet", lambda: damped(daily, keys)))
        parts.append(_cached(work / f"{tag}_series_gbt.parquet",
                             lambda: per_series_gbt(daily, keys)))
        say(f"{period}: the app's per-series methods done")
        for name, log, use_weather in [("chronos", False, False), ("chronos_log", True, False),
                                       ("chronos_weather", False, True),
                                       ("chronos_log_weather", True, True)]:
            path = work / f"{tag}_{name}.parquet"
            if not path.exists():
                pipeline = pipeline or pretrained.load()
            parts.append(_cached(path, lambda: chronos(
                pipeline, daily, weather, rows, keys, name, log, use_weather, say)))

        frame = base
        for part in parts:
            frame = frame.merge(part, on=KEYS, how="left")
        frames[period] = frame.assign(persistence=frame["today_value"])

    names = ["persistence", "damped", "series_gbt", "weather", "neighbours", "chronos",
             "chronos_log", "chronos_weather", "chronos_log_weather"]
    frames = {k: f.dropna(subset=names + ["actual"]) for k, f in frames.items()}
    select, test = frames["select"], frames["test"].copy()
    on_select = score(select, names)
    best_chronos = max((n for n in names if n.startswith("chronos")),
                       key=lambda n: on_select[n]["skill"])
    best_weather = max(("weather", "neighbours"), key=lambda n: on_select[n]["skill"])
    weight = best_weight(select, best_chronos, best_weather)
    test["blend"] = weight * test[best_chronos] + (1 - weight) * test[best_weather]
    test["per_series"] = per_series_choice(
        select, test, ["persistence", "damped", "series_gbt", "weather"])
    report = {
        "periods": periods, "every": args.every,
        "rows": {"select": len(select), "test": len(test)},
        "series": int(test.groupby(["city", "parameter"]).ngroups),
        "chosen_on_selection": {"chronos": best_chronos, "weather": best_weather,
                                "chronos_share_of_blend": weight},
        "selection": on_select,
        "test": score(test, names + ["blend", "per_series"]),
    }
    (work / f"report_every{args.every}.json").write_text(json.dumps(report, indent=1))
    say(json.dumps({"chosen": report["chosen_on_selection"], "rows": report["rows"],
                    "test_skill": {n: round(v["skill"], 4) for n, v in report["test"].items()}},
                   indent=1))


if __name__ == "__main__":
    main()
