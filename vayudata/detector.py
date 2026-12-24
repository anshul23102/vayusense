"""A learned check on each station-hour: what should this station read right now?

For every pollutant, gradient boosting predicts the low and high quantiles of a station's
value from the other stations of its city at that hour, the station's own past (a day and a
week back), and the time. A reading well outside that range is suspect. It only warns: nothing
is removed from averages because of it.
"""
from __future__ import annotations

from dataclasses import dataclass, field

import numpy as np
import pandas as pd
from sklearn.ensemble import HistGradientBoostingRegressor

from vayudata import limits

QUANTILES = (0.01, 0.99)
MARGIN = 0.3          # extra room around the range, in log units
MAX_TRAIN_ROWS = 600_000
FEATURES = ["neighbours", "n_neighbours", "day_before", "week_level", "clock", "month"]


def features(flagged: pd.DataFrame) -> pd.DataFrame:
    """Features for every row of `flagged`, on its index. Logs, because pollution is skewed."""
    out = pd.DataFrame(np.nan, index=flagged.index, columns=FEATURES)
    value = np.log1p(flagged["value"].where(flagged["valid"]).clip(lower=0))
    out["clock"] = flagged["hour"].dt.hour
    out["month"] = flagged["hour"].dt.month
    out["n_neighbours"] = 0.0
    for _, group in flagged.groupby(["city", "parameter"], sort=False, observed=True):
        wide = pd.DataFrame({"hour": group["hour"], "station": group["station_id"],
                             "v": value.loc[group.index]}).pivot(
            index="hour", columns="station", values="v")
        full = wide.reindex(pd.date_range(wide.index.min(), wide.index.max(), freq="h"))
        values = full.to_numpy()
        others_median = np.full(values.shape, np.nan)
        others_count = np.zeros(values.shape)
        for j in range(values.shape[1]):
            others = np.delete(values, j, axis=1)
            others_count[:, j] = (~np.isnan(others)).sum(axis=1)
            some = others_count[:, j] > 0
            if some.any():
                others_median[some, j] = np.nanmedian(others[some], axis=1)
        rows = full.index.get_indexer(group["hour"])
        cols = full.columns.get_indexer(group["station_id"])
        out.loc[group.index, "neighbours"] = others_median[rows, cols]
        out.loc[group.index, "n_neighbours"] = others_count[rows, cols]
        out.loc[group.index, "day_before"] = full.shift(24).to_numpy()[rows, cols]
        out.loc[group.index, "week_level"] = (
            full.shift(24).rolling(168, min_periods=48).median().to_numpy()[rows, cols])
    return out


@dataclass
class Detector:
    models: dict = field(default_factory=dict)
    trained_until: pd.Timestamp | None = None
    margin: float = MARGIN

    def bounds(self, flagged: pd.DataFrame, table: pd.DataFrame | None = None) -> pd.DataFrame:
        table = features(flagged) if table is None else table
        out = pd.DataFrame(np.nan, index=flagged.index, columns=["low", "high"])
        for parameter, index in flagged.groupby("parameter", observed=True).groups.items():
            if parameter in self.models:
                low, high = self.models[parameter]
                x = table.loc[index].to_numpy()
                out.loc[index, "low"], out.loc[index, "high"] = low.predict(x), high.predict(x)
        return out

    def suspect(self, flagged: pd.DataFrame, table=None, bounds=None) -> pd.Series:
        bounds = self.bounds(flagged, table) if bounds is None else bounds
        value = flagged["value"].clip(lower=0)
        logged = np.log1p(value)
        above = logged > bounds["high"] + self.margin
        below = logged < bounds["low"] - self.margin
        # a few micrograms either way is noise, however large the ratio
        room = flagged["parameter"].astype(str).map(limits.NEIGHBOUR_FLOOR).astype(float) / 4
        far = ((value - np.expm1(bounds["high"])) > room) | ((np.expm1(bounds["low"]) - value) > room)
        return ((above | below) & far & ~flagged["impossible"]).fillna(False)


def fit(flagged: pd.DataFrame, until: pd.Timestamp | None = None, trees: int = 150,
        table: pd.DataFrame | None = None, seed: int = 0) -> Detector:
    """Train on valid readings, only those before `until` when given."""
    table = features(flagged) if table is None else table
    usable = flagged["valid"] & ~flagged["neighbour"] & (flagged["value"] >= 0)
    if until is not None:
        usable &= flagged["hour"] < until
    model = Detector(trained_until=flagged.loc[usable, "hour"].max())
    for parameter, group in flagged[usable].groupby("parameter", observed=True):
        index = group.index
        if len(index) > MAX_TRAIN_ROWS:
            index = group.sample(MAX_TRAIN_ROWS, random_state=seed).index
        x = table.loc[index].to_numpy()
        y = np.log1p(flagged.loc[index, "value"].to_numpy())
        model.models[parameter] = tuple(
            HistGradientBoostingRegressor(loss="quantile", quantile=q, max_iter=trees,
                                          learning_rate=0.08, random_state=seed).fit(x, y)
            for q in QUANTILES)
    return model
