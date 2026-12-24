"""Plant known faults in clean data, so a detector can be scored."""
from __future__ import annotations

import numpy as np
import pandas as pd

from vayudata import limits

# fault: how many hours it lasts
KINDS = {"stuck": 24, "spike": 1, "drift": 24 * 14, "scale": 48, "zeros": 12}


def inject(clean: pd.DataFrame, kinds: list[str], seed: int, share: float = 0.01):
    """(dirty copy, boolean Series marking the altered rows). `share` of rows are targeted."""
    rng = np.random.default_rng(seed)
    out = clean.copy()
    values = out["value"].to_numpy(float).copy()
    original = values.copy()
    order = out.sort_values(["station_id", "parameter", "hour"]).index
    position = out.index.get_indexer(order)
    series = out.loc[order, ["station_id", "parameter"]]
    starts = np.flatnonzero((series != series.shift()).any(axis=1).to_numpy())
    ends = np.append(starts[1:], len(series))
    parameters = series["parameter"].astype(str).to_numpy()
    used = np.zeros(len(out), bool)
    for kind in kinds:
        length = KINDS[kind]
        fits = np.flatnonzero(ends - starts > length)
        if not len(fits):
            continue
        wanted = max(1, int(share * len(out) / len(kinds) / length))
        for _ in range(wanted):
            s = rng.choice(fits)
            first = rng.integers(starts[s], ends[s] - length)
            rows = position[first:first + length]
            if used[rows].any():
                continue
            used[rows] = True
            if kind == "stuck":
                values[rows] = values[rows[0]]
            elif kind == "spike":
                values[rows] = values[rows] * 6 + limits.SPIKE_FLOOR[parameters[first]]
            elif kind == "drift":
                values[rows] = values[rows] * np.linspace(1.0, 3.0, length)
            elif kind == "scale":
                values[rows] = values[rows] * 5
            elif kind == "zeros":
                values[rows] = 0.0
    out["value"] = values
    return out, pd.Series(~np.isclose(values, original), index=out.index)
