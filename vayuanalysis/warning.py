"""Will the air be very poor in one to three days?

A classifier over the same inputs as the forecaster. It is judged by precision (how many
warnings came true) and recall (how many bad days were warned of), above all on first bad days,
which "it is bad today, so it will be bad tomorrow" can never catch.
"""
from __future__ import annotations

import numpy as np
import pandas as pd
from sklearn.ensemble import HistGradientBoostingClassifier

from vayuanalysis.episodes import VERY_POOR_PM25

HORIZONS = (1, 2, 3)


class Fitted:
    def __init__(self, classifier, features):
        self.classifier, self.features = classifier, features

    def probability(self, rows: pd.DataFrame) -> np.ndarray:
        return self.classifier.predict_proba(rows[self.features])[:, 1]


def _bad_then(rows: pd.DataFrame) -> pd.Series:
    return np.expm1(rows["today"] + rows["target"]) > VERY_POOR_PM25


def fit(train: pd.DataFrame, features: list[str]) -> Fitted:
    train = train.dropna(subset=["target"])
    classifier = HistGradientBoostingClassifier(
        max_iter=150, learning_rate=0.05, min_samples_leaf=50, l2_regularization=1.0,
        random_state=0).fit(train[features], _bad_then(train))
    return Fitted(classifier, features)


def walk_forward(rows: pd.DataFrame, features: list[str], start: str, end: str,
                 fit=fit) -> pd.DataFrame:
    """Refit every month and give each day of that month a probability."""
    frames = []
    end = pd.Timestamp(end)
    for month in pd.date_range(start, end, freq="MS"):
        train = rows[(rows["target_date"] < month) & rows["target"].notna()]
        test = rows[(rows["date"] >= month) & (rows["date"] < month + pd.offsets.MonthBegin())
                    & (rows["date"] <= end) & rows["target"].notna()]
        if test.empty:
            continue
        frames.append(test[["city", "date", "h", "target_date"]].assign(
            probability=fit(train, features).probability(test), actual=_bad_then(test),
            bad_today=np.expm1(test["today"]) > VERY_POOR_PM25))
    return pd.concat(frames, ignore_index=True)


def score(actual, warned, bad_today) -> dict:
    actual, warned = np.asarray(actual, bool), np.asarray(warned, bool)
    fresh = ~np.asarray(bad_today, bool)

    def ratios(a, w):
        hits = int((a & w).sum())
        return (round(hits / w.sum(), 3) if w.sum() else 0.0,
                round(hits / a.sum(), 3) if a.sum() else 0.0)

    precision, recall = ratios(actual, warned)
    onset_precision, onset_recall = ratios(actual[fresh], warned[fresh])
    return {"precision": precision, "recall": recall, "onset_precision": onset_precision,
            "onset_recall": onset_recall, "events": int(actual.sum()),
            "onsets": int(actual[fresh].sum()), "warnings": int(warned.sum()), "n": int(len(actual))}


def choose_threshold(probability, actual) -> float:
    """The cut with the best balance of precision and recall (F1)."""
    probability, actual = np.asarray(probability), np.asarray(actual, bool)
    best, best_f1 = 0.5, -1.0
    for cut in np.arange(0.05, 0.96, 0.01):
        warned = probability > cut
        f1 = 2 * (warned & actual).sum() / max(warned.sum() + actual.sum(), 1)
        if f1 > best_f1:
            best, best_f1 = float(round(cut, 2)), float(f1)
    return best
