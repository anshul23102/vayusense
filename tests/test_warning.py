import numpy as np
import pandas as pd
import pytest

from vayuanalysis import warning


def _rows(n=900, seed=0):
    """Calm days bring very poor air the next day, whatever today looks like."""
    rng = np.random.default_rng(seed)
    dates = pd.date_range("2024-01-01", periods=n)
    wind = rng.uniform(0, 10, n)
    today = np.where(rng.random(n) < 0.3, 150.0, 60.0)
    then = np.where(wind < 2, 180.0, 60.0)
    return pd.DataFrame({
        "city": "Delhi", "parameter": "pm25", "date": dates, "h": 1,
        "target_date": dates + pd.Timedelta("1D"), "today": np.log1p(today), "wind": wind,
        "target": np.log1p(then) - np.log1p(today)})


def test_precision_and_recall_are_counted_overall_and_for_first_bad_days():
    got = warning.score(actual=[True, True, False, False], warned=[True, False, True, False],
                        bad_today=[True, False, False, False])
    assert (got["precision"], got["recall"]) == (0.5, 0.5)
    assert (got["onset_precision"], got["onset_recall"]) == (0.0, 0.0)
    assert got["events"] == 2 and got["onsets"] == 1


def test_the_threshold_is_the_one_with_the_best_balance():
    probability = np.array([0.9, 0.6, 0.3, 0.2, 0.1])
    actual = np.array([True, True, True, False, False])
    assert 0.2 <= warning.choose_threshold(probability, actual) < 0.3   # warns when above it


def test_it_warns_of_bad_days_that_persistence_cannot_see():
    rows = _rows()
    out = warning.walk_forward(rows, ["today", "wind", "h"], start="2025-09-01", end="2026-05-01")
    got = warning.score(out["actual"], out["probability"] > 0.5, out["bad_today"])
    assert got["onset_recall"] > 0.9 and got["precision"] > 0.9


def test_it_never_trains_on_what_it_is_about_to_warn_of():
    seen = []

    def fit(train, features):
        seen.append(train["target_date"].max())
        return warning.fit(train, features)

    warning.walk_forward(_rows(), ["today", "wind", "h"], start="2025-09-01", end="2025-10-31",
                         fit=fit)
    assert seen[0] < pd.Timestamp("2025-09-01") and seen[1] < pd.Timestamp("2025-10-01")
