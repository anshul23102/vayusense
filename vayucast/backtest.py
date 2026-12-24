"""Walk forward through time: refit every month, predict that month, never look ahead."""
from __future__ import annotations

import numpy as np
import pandas as pd

from vayucast import model


def walk_forward(rows: pd.DataFrame, features: list[str], start: str, end: str,
                 fit=model.fit) -> pd.DataFrame:
    frames = []
    end = pd.Timestamp(end)
    for month in pd.date_range(start, end, freq="MS"):
        train = rows[(rows["target_date"] < month) & rows["target"].notna()]
        test = rows[(rows["date"] >= month) & (rows["date"] < month + pd.offsets.MonthBegin())
                    & (rows["date"] <= end) & rows["target"].notna()]
        if test.empty:
            continue
        predicted = fit(train, features).predict(test)
        today = np.expm1(test["today"])
        frames.append(test[["city", "parameter", "date", "h", "target_date"]].assign(
            actual=np.expm1(test["today"] + test["target"]), today_value=today,
            low=predicted["low"], mid=predicted["mid"], high=predicted["high"]))
    return pd.concat(frames, ignore_index=True)


def summarise(scored: pd.DataFrame, by: list[str]) -> pd.DataFrame:
    """Skill is the share of the persistence error that the model removes."""
    d = scored.assign(
        error=(scored["mid"] - scored["actual"]).abs(),
        persistence=(scored["today_value"] - scored["actual"]).abs(),
        inside=(scored["actual"] >= scored["low"] - 1e-9) & (scored["actual"] <= scored["high"] + 1e-9))
    out = d.groupby(by).agg(mae=("error", "mean"), mae_persistence=("persistence", "mean"),
                            coverage=("inside", "mean"), n=("error", "size")).reset_index()
    out["skill"] = 1 - out["mae"] / out["mae_persistence"]
    return out
