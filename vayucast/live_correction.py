"""Correct a forecast that starts from old data with today's government reading.

The archive runs three to five days behind, so its forecast for tomorrow is really a four to
six day one. CPCB's hourly feed does have today. If today's air is worse than the forecast
expected, tomorrow's probably is too: move it by the share of today's miss that has lasted
in the past. The shares are learned per pollutant from months before the ones scored.

The feed keeps no history, so the test rebuilds what it would have shown from the stations'
own hours: each station's 24-hour mean as a rounded index score, averaged over the city.

    python -m vayucast.live_correction --work DIR    DIR holds benchmark.fair_test's predictions
"""
from __future__ import annotations

import argparse
import json
from datetime import datetime
from pathlib import Path

import numpy as np
import pandas as pd

from agents.aqi import ARCHIVE_UNITS, MIN_POLLUTANTS, concentration_for, pollutant_aqi

TABLE = Path(__file__).resolve().parents[1] / "benchmark" / "live_correction.json"
PARAMETERS = ("pm25", "pm10", "no2", "so2")     # the feed's score is a 24-hour mean for these
HOURS = (0, 6, 12, 18)                           # times of day the test looks at the feed
MIN_HOURS = 16
MAX_GAP = 9          # some cities' archives run later than the usual three to five days
DAYS_AFTER = 7       # further than this, the weather used in the test did not exist yet on the day
KEYS = ["parameter", "gap", "h"]


def _ends(column: str) -> list[str]:
    return [f"{column}_low", f"{column}_high"]


def expected_now(logs: list[float], gap: int, hour: float) -> float:
    """What the forecast expected the feed's last 24 hours to average, in logs. `logs` holds
    the last measured day, then each forecast day; `gap` counts days from the first to today."""
    today = hour / 24
    return today * logs[gap] + (1 - today) * logs[gap - 1]


# ---------- what the feed would have shown ----------

def feed_history(hourly: pd.DataFrame, start: str) -> pd.DataFrame:
    """One city's rows (parameter, day, hour, seen): the concentration behind the feed's score."""
    d = hourly[hourly["parameter"].isin(PARAMETERS) & (hourly["value"] > 0)
               & (hourly["hour"] >= pd.Timestamp(start) - pd.Timedelta(days=2))]
    out = []
    for parameter, g in d.groupby("parameter"):
        wide = g.pivot_table(index="hour", columns="station_id", values="value")
        wide = wide.reindex(pd.date_range(wide.index.min(), wide.index.max(), freq="h"))
        # the 24 hours before each reading time, not counting the hour that starts then
        mean = wide.rolling(24, min_periods=MIN_HOURS).mean().shift(1)
        mean = mean[mean.index.hour.isin(HOURS)]
        score = mean.map(lambda v: np.nan if np.isnan(v) else pollutant_aqi(parameter, v))
        city = score.mean(axis=1).dropna().round()
        out.append(pd.DataFrame({
            "parameter": parameter, "day": city.index.normalize(), "hour": city.index.hour,
            "seen": [concentration_for(parameter, s) for s in city]}))
    return pd.concat(out, ignore_index=True) if out else pd.DataFrame()


def cases(predicted: pd.DataFrame, feed: pd.DataFrame, column: str = "blend") -> pd.DataFrame:
    """Every (issue day, gap, reading time, target day after today), with today's miss."""
    p = predicted[predicted["parameter"].isin(PARAMETERS)]
    series = ["city", "parameter", "date"]
    wide = np.log1p(p.pivot_table(index=series, columns="h", values=column))
    wide[0] = np.log1p(p.groupby(series)["today_value"].first())
    frames = []
    for gap in range(1, MAX_GAP + 1):
        known = wide[[gap - 1, gap]].dropna().reset_index()
        known["day"] = known["date"] + pd.Timedelta(days=gap)
        known = known.merge(feed, on=["city", "parameter", "day"])
        known["miss_now"] = np.log1p(known["seen"]) - expected_now(
            [known[n] if n in known else None for n in range(gap + 1)], gap, known["hour"])
        after = p[(p["h"] > gap) & (p["h"] <= gap + DAYS_AFTER)][series + ["h", "actual", column] + [c for c in _ends(column) if c in p]]
        frames.append(known[series + ["hour", "seen", "miss_now"]].merge(after, on=series).assign(gap=gap))
    out = pd.concat(frames, ignore_index=True)
    out["miss"] = np.log1p(out["actual"]) - np.log1p(out[column])
    return out


# ---------- learning and using the shares ----------

def fit(rows: pd.DataFrame) -> dict:
    """{parameter: {"gap-h": [offset, share]}}: a straight line from today's miss to the later one.
    The offset absorbs a steady difference between the feed and the archive."""
    out: dict = {}
    for (parameter, gap, h), g in rows.groupby(KEYS):
        x, y = g["miss_now"].to_numpy(), g["miss"].to_numpy()
        share = float(np.clip(np.cov(x, y)[0, 1] / x.var(ddof=1), 0, 1))
        out.setdefault(parameter, {})[f"{gap}-{h}"] = [
            round(float(y.mean() - share * x.mean()), 4), round(share, 4)]
    return out


def correct(value, offset, share, miss_now):
    return np.clip(np.expm1(np.log1p(value) + offset + share * miss_now), 0, None)


def apply(rows: pd.DataFrame, table: dict, column: str = "blend") -> np.ndarray:
    pairs = np.array([table[p][f"{g}-{h}"] for p, g, h in zip(rows["parameter"], rows["gap"], rows["h"])])
    return correct(rows[column].to_numpy(), pairs[:, 0], pairs[:, 1], rows["miss_now"].to_numpy())


# ---------- how wide the range should be once today is known ----------

def _spread(rows: pd.DataFrame, corrected: np.ndarray, column: str) -> tuple[np.ndarray, ...]:
    """In logs: the corrected middle, and how far the forecast's own range reached either side."""
    low, middle, high = (np.log1p(rows[c].to_numpy()) for c in (f"{column}_low", column, f"{column}_high"))
    return np.log1p(corrected), np.maximum(middle - low, 0.01), np.maximum(high - middle, 0.01)


def fit_width(rows: pd.DataFrame, corrected: np.ndarray, column: str = "blend") -> dict:
    """{parameter: {"gap-h": k}}: the range times k held 80% of the actual values."""
    middle, down, up = _spread(rows, corrected, column)
    off = np.log1p(rows["actual"].to_numpy()) - middle
    needed = rows[KEYS].assign(k=np.where(off > 0, off / up, -off / down))
    out: dict = {}
    for (parameter, gap, h), k in needed.groupby(KEYS)["k"].quantile(0.8).items():
        out.setdefault(parameter, {})[f"{gap}-{h}"] = round(float(k), 3)
    return out


def narrow(middle, low, high, k):
    """The range around a corrected middle, k times as wide as it was, in logs."""
    m = np.log1p(middle)
    return (np.expm1(m - k * (m - np.log1p(low))), np.expm1(m + k * (np.log1p(high) - m)))


def score_width(rows: pd.DataFrame, corrected: np.ndarray, widths: dict, column: str = "blend") -> list[dict]:
    """How often each range held the actual value, and its mean width, by days after today."""
    middle, down, up = _spread(rows, corrected, column)
    k = np.array([widths[p][f"{g}-{h}"] for p, g, h in zip(rows["parameter"], rows["gap"], rows["h"])])
    y = np.log1p(rows["actual"].to_numpy())
    d = rows[["parameter", "gap"]].assign(after=rows["h"] - rows["gap"], winter=rows["date"].dt.month.isin([11, 12, 1, 2]))
    for name, scale in (("before", 1.0), ("after_width", k)):
        low, high = middle - scale * down, middle + scale * up
        d[f"{name}_held"] = (y >= low) & (y <= high)
        d[f"{name}_width"] = np.expm1(high) - np.expm1(low)
    out = []
    for (parameter, gap, after), g in d.groupby(["parameter", "gap", "after"]):
        out.append({"parameter": parameter, "gap": int(gap), "days_after_today": int(after), "n": len(g),
                    "held_before": round(float(g["before_held"].mean()), 3),
                    "held": round(float(g["after_width_held"].mean()), 3),
                    "held_in_winter": round(float(g.loc[g["winter"], "after_width_held"].mean()), 3),
                    "width_before": round(float(g["before_width"].mean()), 2),
                    "width": round(float(g["after_width_width"].mean()), 2)})
    return out


def score(rows: pd.DataFrame, corrected: np.ndarray, column: str = "blend") -> list[dict]:
    """Mean error of the plain forecast, the corrected one, and "same as now", by days after today."""
    d = rows.assign(after=rows["h"] - rows["gap"], corrected=corrected)
    out = []
    for (parameter, gap, after), g in d.groupby(["parameter", "gap", "after"]):
        error = lambda c: round(float((g[c] - g["actual"]).abs().mean()), 3)
        out.append({"parameter": parameter, "gap": int(gap), "days_after_today": int(after), "n": len(g),
                    "mae_forecast": error(column), "mae_corrected": error("corrected"), "mae_same_as_now": error("seen")})
    return out


def _indices(values: pd.DataFrame) -> pd.DataFrame:
    """Rows by pollutant columns of concentrations -> index per row, by CPCB's rule."""
    subs = pd.DataFrame({p: [pollutant_aqi(p, v, ARCHIVE_UNITS[p]) if v == v else np.nan
                             for v in values[p]] for p in values}, index=values.index)
    enough = (subs.notna().sum(axis=1) >= MIN_POLLUTANTS) & subs[["pm25", "pm10"]].notna().any(axis=1)
    return subs.max(axis=1).where(enough)


def index_score(everything: pd.DataFrame, rows: pd.DataFrame, corrected: np.ndarray, hour: int = 6) -> list[dict]:
    """How often the forecast index falls in the right category, for the first days after today."""
    keys = ["city", "date", "h"]
    band = lambda index: np.searchsorted([50, 100, 200, 300, 400], index)
    wide = lambda column: everything.pivot_table(index=keys, columns="parameter", values=column)
    plain, actual = wide("blend"), _indices(wide("actual"))
    out = []
    for gap in (1, 4, 5):
        some = rows.assign(corrected=corrected)[(rows["gap"] == gap) & (rows["hour"] == hour)]
        better = some.pivot_table(index=keys, columns="parameter", values="corrected")
        ours = _indices(better.combine_first(plain).reindex(better.index))
        # what a visitor would know at that hour: the feed's own index
        now = _indices(some.pivot_table(index=["city", "date"], columns="parameter", values="seen"))
        for after in range(1, DAYS_AFTER + 1):
            o = ours[ours.index.get_level_values("h") == gap + after]
            d = pd.DataFrame({"ours": o, "actual": actual.reindex(o.index)})
            d["now"] = now.reindex(d.index.droplevel("h")).to_numpy()
            d = d.dropna()
            steps = lambda c: np.abs(band(d[c]) - band(d["actual"]))
            out.append({"gap": gap, "days_after_today": after, "n": len(d),
                        "right_category": round(float((steps("ours") == 0).mean()), 3),
                        "within_one_category": round(float((steps("ours") <= 1).mean()), 3),
                        "index_mae": round(float((d["ours"] - d["actual"]).abs().mean()), 1),
                        "same_as_today_right_category": round(float((steps("now") == 0).mean()), 3),
                        "same_as_today_index_mae": round(float((d["now"] - d["actual"]).abs().mean()), 1)})
    return out


def predictions(work: Path, period: str) -> pd.DataFrame:
    keys = ["city", "parameter", "date", "h"]
    ours = pd.read_parquet(work / f"{period}_weather.parquet")
    other = pd.read_parquet(work / f"{period}_every5_chronos_log_weather.parquet")
    both = ours.merge(other, on=keys)
    for part in ("", "_low", "_high"):
        both[f"blend{part}"] = (both[f"weather{part}"] + both[f"chronos_log_weather{part}"]) / 2
    return both


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--work", type=Path, required=True)
    work = ap.parse_args().work
    feed = pd.concat([feed_history(pd.read_parquet(f, columns=["station_id", "parameter", "hour", "value"]),
                                   "2025-06-01").assign(city=f.stem)
                      for f in sorted(Path("data/hourly").glob("*.parquet"))], ignore_index=True)
    feed.to_parquet(work / "feed.parquet", index=False)
    held_out = predictions(work, "test")
    select, test = cases(predictions(work, "select"), feed), cases(held_out, feed)
    # what is learned may not come from days that are scored
    select = select[select["date"] + pd.to_timedelta(select["h"], unit="D") < held_out["date"].min()]
    table = fit(select)
    corrected = apply(test, table)
    widths = fit_width(select, apply(select, table))
    TABLE.write_text(json.dumps({
        "built": datetime.now().date().isoformat(),
        "learned_on": [str(select["date"].min().date()), str(select["date"].max().date())],
        "scored_on": [str(test["date"].min().date()), str(test["date"].max().date())],
        "feed": "rebuilt from station hours as rounded index scores averaged over each city",
        "shares": table, "widths": widths, "test": score(test, corrected),
        "width_test": score_width(test, corrected, widths),
        "index_test": index_score(held_out, test, corrected)}, indent=1) + "\n")
    t = pd.DataFrame(json.loads(TABLE.read_text())["test"])
    print(pd.DataFrame(json.loads(TABLE.read_text())["index_test"]).to_string())
    t["cut"] = 1 - t["mae_corrected"] / t["mae_forecast"]
    t["against_same_as_now"] = 1 - t["mae_corrected"] / t["mae_same_as_now"]
    t["plain_against_same_as_now"] = 1 - t["mae_forecast"] / t["mae_same_as_now"]
    print(t.groupby(["gap", "days_after_today"])[["cut", "against_same_as_now", "plain_against_same_as_now"]].mean().round(3).to_string())
    print(pd.DataFrame(json.loads(TABLE.read_text())["width_test"]).query("gap == 4 and days_after_today <= 2").to_string())
    print(t[(t["gap"] == 4) & (t["days_after_today"] == 1)].round(3).to_string())


if __name__ == "__main__":
    main()
