"""How good the index forecast is one to seven days from today, and which days may be shown.

The rule was written down before the results were seen. A day is shown when, over a year of
test days and with the archive as late as it usually is (GAPS):
  1. it names the right one of CPCB's six categories more often than both "same as today" and
     "the average of the last week", and the gain is above zero in 95% resampling by fortnight;
  2. its 80% range for the index held the actual index at least 75% of the time.

    python -m benchmark.week_ahead_score --work DIR      after benchmark.week_ahead
"""
from __future__ import annotations

import argparse
import json
from datetime import date
from pathlib import Path

import numpy as np
import pandas as pd

from agents.aqi import ARCHIVE_UNITS, pollutant_aqi
from vayucast import live_correction as lc
from vayucast import run

REPORT = Path(__file__).with_name("week_ahead.json")
GAPS = (4, 5)            # how many days the archive is behind on an ordinary day
LATE = (6, 7, 8, 9)      # and in cities where it runs later: each is held to the same rule by itself
HOUR = 6                 # the reading a visitor would see in the morning
MIN_HELD = 0.75
BANDS = [50, 100, 200, 300, 400]
KEYS = ["city", "date", "h"]
band = lambda index: np.searchsorted(BANDS, index)


def corrected_rows(cases: pd.DataFrame, table: dict) -> pd.DataFrame:
    """The forecast as the app would show it: moved by today's reading, with its narrowed range."""
    middle = lc.apply(cases, table["shares"])
    k = np.array([table["widths"][p][f"{g}-{h}"] for p, g, h in zip(cases["parameter"], cases["gap"], cases["h"])])
    pairs = np.array([table["shares"][p][f"{g}-{h}"] for p, g, h in zip(cases["parameter"], cases["gap"], cases["h"])])
    ends = [lc.correct(cases[c].to_numpy(), pairs[:, 0], pairs[:, 1], cases["miss_now"].to_numpy())
            for c in ("blend_low", "blend_high")]
    low, high = lc.narrow(middle, *ends, k)
    return cases.assign(value=middle, low=low, high=high)


def index_days(predicted: pd.DataFrame, cases: pd.DataFrame, daily: pd.DataFrame, gap: int) -> pd.DataFrame:
    """One row per city, issue day and day ahead: forecast index, its range, the truth, two simple guesses."""
    some = cases[(cases["gap"] == gap) & (cases["hour"] == HOUR)]
    rest = predicted[(predicted["h"] > gap) & (predicted["h"] <= gap + lc.DAYS_AFTER)
                     & ~predicted["parameter"].isin(lc.PARAMETERS)]
    rest = rest.assign(value=rest["blend"], low=rest["blend_low"], high=rest["blend_high"])
    both = pd.concat([some, rest], ignore_index=True)
    wide = lambda column: both.pivot_table(index=KEYS, columns="parameter", values=column)
    values, low, high, actual = (wide(c) for c in ("value", "low", "high", "actual"))
    out = pd.DataFrame({"ours": lc._indices(values), "actual": lc._indices(actual.reindex(values.index))})
    sub = pd.DataFrame({p: [pollutant_aqi(p, v, ARCHIVE_UNITS[p]) if v == v else -1 for v in values[p]]
                        for p in values}, index=values.index)
    lead = sub.idxmax(axis=1)
    pick = lambda table: [pollutant_aqi(p, table.at[i, p], ARCHIVE_UNITS[p]) if table.at[i, p] == table.at[i, p] else np.nan
                          for i, p in lead.items()]
    out["low"], out["high"] = pick(low), pick(high)
    now = lc._indices(some.pivot_table(index=["city", "date"], columns="parameter", values="seen"))
    out["same_as_today"] = now.reindex(out.index.droplevel("h")).to_numpy()
    week = (daily[daily["mean"] > 0].set_index("date").groupby(["city", "parameter"])["mean"]
            .rolling("7D", min_periods=3).mean().rename("mean").reset_index()
            .pivot_table(index=["city", "date"], columns="parameter", values="mean"))
    issued = pd.MultiIndex.from_tuples(sorted({(c, d) for c, d, _ in out.index}), names=["city", "date"])
    out["last_week_average"] = lc._indices(week.reindex(issued)).reindex(out.index.droplevel("h")).to_numpy()
    out = out.dropna().reset_index()
    return out.assign(gap=gap, days_from_today=out["h"] - gap)


def gain(d: pd.DataFrame, other: str, draws: int = 2000) -> tuple[float, float, float]:
    """How many more days in 100 we name the right category than `other`, with a 95% interval.
    Whole fortnights are resampled: neighbouring days and cities share their weather."""
    right = lambda c: (band(d[c]) == band(d["actual"])).astype(float)
    by = pd.DataFrame({"diff": right("ours") - right(other), "n": 1.0,
                       "block": (d["date"] - d["date"].min()).dt.days // 14}).groupby("block")[["diff", "n"]].sum().to_numpy()
    picks = np.random.default_rng(0).integers(0, len(by), (draws, len(by)))
    sums = by[picks].sum(axis=1)
    low, high = np.percentile(100 * sums[:, 0] / sums[:, 1], [2.5, 97.5])
    return tuple(round(float(v), 1) for v in (100 * by[:, 0].sum() / by[:, 1].sum(), low, high))


def score_day(d: pd.DataFrame) -> dict:
    off = np.abs(band(d["ours"]) - band(d["actual"]))
    right = lambda c: round(100 * float((band(d[c]) == band(d["actual"])).mean()), 1)
    winter = d[d["date"].dt.month.isin([11, 12, 1, 2])]
    bad = d[d["actual"] > 200]
    held = float(((d["actual"] >= d["low"]) & (d["actual"] <= d["high"])).mean())
    out = {"n": len(d), "right_category_pct": right("ours"), "within_one_category_pct": round(100 * float((off <= 1).mean()), 1),
           "same_as_today_pct": right("same_as_today"), "last_week_average_pct": right("last_week_average"),
           "right_category_in_winter_pct": round(100 * float((band(winter["ours"]) == band(winter["actual"])).mean()), 1),
           "poor_or_worse_days_foreseen_pct": round(100 * float((bad["ours"] > 200).mean()), 1),
           "typical_error": round(float((d["ours"] - d["actual"]).abs().mean()), 1),
           "typical_error_same_as_today": round(float((d["same_as_today"] - d["actual"]).abs().mean()), 1),
           "typical_error_last_week_average": round(float((d["last_week_average"] - d["actual"]).abs().mean()), 1),
           "range_held_pct": round(100 * held, 1), "range_width": round(float((d["high"] - d["low"]).mean()), 0),
           "gain_over_same_as_today": gain(d, "same_as_today"), "gain_over_last_week_average": gain(d, "last_week_average")}
    out["shown"] = bool(out["gain_over_same_as_today"][1] > 0 and out["gain_over_last_week_average"][1] > 0
                        and held >= MIN_HELD)
    return out


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--work", type=Path, required=True)
    work = ap.parse_args().work
    table = json.loads(lc.TABLE.read_text())
    predicted = lc.predictions(work, "test")
    cases = corrected_rows(lc.cases(predicted, pd.read_parquet(work / "feed.parquet")), table)
    daily = run.load_daily()
    days = pd.concat([index_days(predicted, cases, daily, gap) for gap in GAPS], ignore_index=True)
    days.to_parquet(work / "index_days.parquet", index=False)
    rows = [{"days_from_today": int(n), **score_day(g)} for n, g in days.groupby("days_from_today")]
    # a week with a hole in it would confuse: stop at the first day that fails
    reach = lambda rows: next((r["days_from_today"] - 1 for r in rows if not r["shown"]), rows[-1]["days_from_today"])
    late = {}
    for gap in LATE:
        some = index_days(predicted, cases, daily, gap)
        late[gap] = [{"days_from_today": int(n), **score_day(g)} for n, g in some.groupby("days_from_today")]
        print("archive", gap, "days behind:", [(r["days_from_today"], r["right_category_pct"], r["same_as_today_pct"],
              r["last_week_average_pct"], r["range_held_pct"], r["shown"]) for r in late[gap]])
    REPORT.write_text(json.dumps({
        "built": date.today().isoformat(), "scored_on": [str(days["date"].min().date()), str(days["date"].max().date())],
        "archive_days_behind": list(GAPS), "rule": " ".join(__doc__.split("\n\n")[1].split()),
        "days": rows, "shown_days": reach(rows),
        "late": {gap: {"shown_days": reach(r), "days": r} for gap, r in late.items()}}, indent=1) + "\n")
    print(pd.DataFrame(rows).T.to_string())
    print("shown days:", reach(rows), {gap: reach(r) for gap, r in late.items()})


if __name__ == "__main__":
    main()
