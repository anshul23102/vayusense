"""One gradient boosting model for all cities and pollutants, with a calibrated 80% range."""
from __future__ import annotations

import numpy as np
import pandas as pd
from sklearn.ensemble import HistGradientBoostingRegressor

QUANTILES = {"low": 0.1, "mid": 0.5, "high": 0.9}
COVERAGE = 0.8
CALIBRATION_DAYS = 90
MAX_ROWS = 700_000


class Fitted:
    def __init__(self, models: dict, widen: float, features: list[str]):
        self.models, self.widen, self.features = models, widen, features

    def predict(self, rows: pd.DataFrame) -> pd.DataFrame:
        x = rows[self.features]
        low, mid, high = (self.models[k].predict(x) for k in ("low", "mid", "high"))
        low = np.minimum(low - self.widen, mid)
        high = np.maximum(high + self.widen, mid)
        today = rows["today"].to_numpy()
        value = lambda change: np.clip(np.expm1(today + change), 0, None)
        return pd.DataFrame({"low": value(low), "mid": value(mid), "high": value(high)},
                            index=rows.index)


def _quantiles(rows: pd.DataFrame, features: list[str]) -> dict:
    if len(rows) > MAX_ROWS:
        rows = rows.sample(MAX_ROWS, random_state=0)
    return {name: HistGradientBoostingRegressor(
        loss="quantile", quantile=q, max_iter=150, learning_rate=0.08,
        min_samples_leaf=100, l2_regularization=1.0, random_state=0)
        .fit(rows[features], rows["target"]) for name, q in QUANTILES.items()}


def fit(train: pd.DataFrame, features: list[str]) -> Fitted:
    """Conformalised quantile regression: the newest days are held out once to see how far the
    range misses, and the range of the final models is widened (or narrowed) by that much."""
    train = train.dropna(subset=["target"])
    cut = train["target_date"].max() - pd.Timedelta(days=CALIBRATION_DAYS)
    early, late = train[train["target_date"] <= cut], train[train["target_date"] > cut]
    widen = 0.0
    if len(early) and len(late):
        trial = _quantiles(early, features)
        miss = np.maximum(trial["low"].predict(late[features]) - late["target"],
                          late["target"] - trial["high"].predict(late[features]))
        widen = float(np.quantile(miss, COVERAGE))
    return Fitted(_quantiles(train, features), widen, features)
