"""Score the fault detector.  `python -m vayudata.evaluate` (after `vayudata.build`).

Three periods that never overlap: train (before TUNE_FROM), tune (to TEST_FROM, where the
margin is chosen) and test. Test 1 plants faults in clean test data. Test 2 is a sheet of
100 real flags for a person to judge: there are no true labels for real faults.
"""
from __future__ import annotations

import json
from pathlib import Path

import numpy as np
import pandas as pd

from vayudata import detector
from vayudata.build import HOURLY
from vayudata.inject import KINDS, inject
from vayudata.quality import FLAGS, flag
from vayudata.stations import REGISTRY

TUNE_FROM = pd.Timestamp("2026-04-01")
TEST_FROM = pd.Timestamp("2026-07-01")
MARGINS = [0.0, 0.2, 0.3, 0.5, 0.8, 1.2]
RULES = ["impossible", "stuck", "spike", "all_zero", "neighbour"]
REPORT = Path("benchmark/fault_detector.json")
REVIEW = Path("benchmark/flag_review")
BASE = ["station_id", "city", "parameter", "hour", "value"]


def cities(hourly_dir=HOURLY):
    """(path, rows) one city at a time: 28 million station-hours do not fit in 8 GB at once."""
    for path in sorted(Path(hourly_dir).glob("*.parquet")):
        data = pd.read_parquet(path)
        data["parameter"] = data["parameter"].astype(str)
        yield path, data.drop(columns="model_suspect", errors="ignore").reset_index(drop=True)


def counts(found: pd.Series, truth: pd.Series) -> np.ndarray:
    return np.array([(found & truth).sum(), found.sum(), truth.sum()], dtype=float)


def score(totals: np.ndarray) -> dict:
    hit, found, truth = totals
    return {"precision": round(float(hit / max(found, 1)), 3),
            "recall": round(float(hit / max(truth, 1)), 3)}


def _window(data, start, end):
    """Rows from `start` to `end` plus the eight days the lag features look back."""
    keep = (data["hour"] >= start - pd.Timedelta("8D")) & (data["hour"] < end)
    return data[keep].reset_index(drop=True)


def planted(model, window, start, kinds, seed):
    """Plant `kinds` in the clean rows of `window`; return flags and truth for those rows."""
    clean = window[~window[RULES].any(axis=1)].reset_index(drop=True)
    dirty, truth = inject(clean[BASE], kinds, seed=seed)
    dirty = flag(dirty.assign(_truth=truth.to_numpy()))
    later = dirty["hour"] >= start
    table = detector.features(dirty)
    return dirty, later, table, model.bounds(dirty, table)


def training_sample(per_city: int, seed=0):
    """A bounded sample of each city's pre-tuning rows, with their features."""
    rows, tables = [], []
    for _, data in cities():
        past = data[data["hour"] < TUNE_FROM].reset_index(drop=True)
        if past.empty:
            continue
        table = detector.features(past)
        picked = np.concatenate([
            g.sample(min(per_city, len(g)), random_state=seed).index.to_numpy()
            for _, g in past.groupby("parameter")])
        rows.append(past.loc[picked])
        tables.append(table.loc[picked])
    return (pd.concat(rows, ignore_index=True), pd.concat(tables, ignore_index=True))


def candidates(data, bounds, found, names, per_city=6, seed=0):
    """Real suspect readings that no rule caught, each with the three days around it."""
    only = data[found & ~data[RULES].any(axis=1) & (data["hour"] >= TEST_FROM)]
    out = []
    for _, group in only.groupby("parameter"):
        for i, r in group.sample(min(per_city, len(group)), random_state=seed).iterrows():
            near = data[(data["parameter"] == r["parameter"])
                        & data["hour"].between(r["hour"] - pd.Timedelta("3D"),
                                               r["hour"] + pd.Timedelta("3D"))]
            out.append({"city": r["city"], "station_id": r["station_id"],
                        "name": names.get(r["station_id"]), "parameter": r["parameter"],
                        "hour": r["hour"], "value": float(r["value"]),
                        "low": float(np.expm1(bounds.at[i, "low"])),
                        "high": float(np.expm1(bounds.at[i, "high"])),
                        "around": near.pivot_table(index="hour", columns="station_id",
                                                   values="value")})
    return out


def review_sheet(found: list, n=100, seed=0):
    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt

    REVIEW.mkdir(parents=True, exist_ok=True)
    rng = np.random.default_rng(seed)
    by_parameter: dict[str, list] = {}
    for i in rng.permutation(len(found)):
        by_parameter.setdefault(found[i]["parameter"], []).append(found[i])
    picked = []
    while len(picked) < n and any(by_parameter.values()):
        for group in by_parameter.values():
            if group and len(picked) < n:
                picked.append(group.pop())
    rows = []
    for number, r in enumerate(picked, 1):
        wide = r["around"]
        fig, ax = plt.subplots(figsize=(9, 3.2))
        if r["station_id"] in wide:
            others = wide.drop(columns=r["station_id"])
            if others.shape[1]:
                ax.plot(others.index, others, color="0.8", lw=0.7)
                ax.plot(others.index, others.median(axis=1), color="0.35", lw=1.4,
                        label="other stations (median)")
            ax.plot(wide.index, wide[r["station_id"]], color="crimson", lw=1.4, label="this station")
        ax.scatter([r["hour"]], [r["value"]], s=60, color="crimson", zorder=5)
        unit = "mg/m3" if r["parameter"] == "co" else "ug/m3"
        ax.set_title(f"{number}. {r['city']}, {r['name']}: {r['parameter']} ({unit})", fontsize=9)
        ax.legend(fontsize=7)
        fig.autofmt_xdate()
        fig.tight_layout()
        fig.savefig(REVIEW / f"{number:03d}.png", dpi=90)
        plt.close(fig)
        rows.append({"id": number, "city": r["city"], "station": r["name"],
                     "parameter": r["parameter"], "hour": r["hour"], "value": round(r["value"], 2),
                     "expected_low": round(r["low"], 2), "expected_high": round(r["high"], 2),
                     "picture": f"{number:03d}.png", "verdict (fault or real)": ""})
    sheet = REVIEW / "review.csv"
    if sheet.exists() and pd.read_csv(sheet).iloc[:, -1].notna().any():
        sheet = REVIEW / "review_new.csv"      # never overwrite a person's marks
    pd.DataFrame(rows).to_csv(sheet, index=False)
    return len(rows)


def main():
    files = len(list(Path(HOURLY).glob("*.parquet")))
    sample, table = training_sample(per_city=detector.MAX_TRAIN_ROWS // files)
    print(f"training on {len(sample):,} sampled station-hours", flush=True)
    model = detector.fit(sample, table=table)
    del sample, table
    print("trained until", model.trained_until, flush=True)

    tune = {m: np.zeros(3) for m in MARGINS}
    for path, data in cities():
        window = _window(data, TUNE_FROM, TEST_FROM)
        if window.empty:
            continue
        dirty, later, table, bounds = planted(model, window, TUNE_FROM, list(KINDS), seed=1)
        for margin in MARGINS:
            model.margin = margin
            found = model.suspect(dirty, table, bounds)
            tune[margin] += counts(found[later], dirty["_truth"][later])
        print("tuned", path.stem, flush=True)
    tried = {m: score(t) for m, t in tune.items()}
    print(tried, flush=True)
    good = {m: s for m, s in tried.items() if s["precision"] >= 0.8}
    f1 = lambda s: 2 * s["precision"] * s["recall"] / max(s["precision"] + s["recall"], 1e-9)
    model.margin = (max(good, key=lambda m: good[m]["recall"]) if good
                    else max(tried, key=lambda m: f1(tried[m])))
    print("margin", model.margin, flush=True)

    names = pd.read_csv(REGISTRY).drop_duplicates("station_id").set_index("station_id")["name"]
    kinds = [("all", list(KINDS))] + [(k, [k]) for k in KINDS]
    totals = {name: {who: np.zeros(3) for who in ("rules", "model", "both")} for name, _ in kinds}
    sizes = {name: 0 for name, _ in kinds}
    examples, flagged_hours, test_hours = [], 0, 0
    rule_counts = {f: 0 for f in FLAGS}
    for path, data in cities():
        end = data["hour"].max() + pd.Timedelta("1h")
        window = _window(data, TEST_FROM, end)
        if len(window) and (window["hour"] >= TEST_FROM).any():
            for name, chosen in kinds:
                dirty, later, table, bounds = planted(model, window, TEST_FROM, chosen, seed=2)
                truth = dirty["_truth"][later]
                by_model = model.suspect(dirty, table, bounds)[later]
                by_rules = dirty[RULES].any(axis=1)[later]
                totals[name]["rules"] += counts(by_rules, truth)
                totals[name]["model"] += counts(by_model, truth)
                totals[name]["both"] += counts(by_rules | by_model, truth)
                sizes[name] += int(later.sum())
        table = detector.features(data)
        bounds = model.bounds(data, table)
        found = model.suspect(data, table, bounds)
        examples += candidates(data, bounds, found, names.to_dict())
        flagged_hours += int(found[data["hour"] >= TEST_FROM].sum())
        test_hours += int((data["hour"] >= TEST_FROM).sum())
        for f in FLAGS:
            rule_counts[f] += int(data[f].sum())
        data.assign(model_suspect=found).to_parquet(path, index=False)
        print("scored", path.stem, flush=True)

    results = {name: {"planted_hours": int(t["rules"][2]), "rows": sizes[name],
                      **{who: score(v) for who, v in t.items()}}
               for name, t in totals.items()}
    sheet = review_sheet(examples)
    report = {
        "periods": {"train_until": str(model.trained_until), "tune_from": str(TUNE_FROM.date()),
                    "test_from": str(TEST_FROM.date())},
        "margin": model.margin, "margins_tried_on_tune_period": tried,
        "planted_faults_on_test_period": results,
        "targets": {"precision": 0.8, "recall": 0.7},
        "share_of_real_test_hours_flagged": round(flagged_hours / max(test_hours, 1), 4),
        "review_flags": sheet,
        "rule_flags_in_data": rule_counts,
    }
    REPORT.write_text(json.dumps(report, indent=1))
    print(json.dumps(results, indent=1))
    print("written", REPORT, "and", sheet, "review items")


if __name__ == "__main__":
    main()
