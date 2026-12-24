import numpy as np
import pandas as pd

from vayucast import backtest, model


def _rows(n=1500, seed=0):
    """A change that the wind fully explains, plus noise."""
    rng = np.random.default_rng(seed)
    dates = pd.date_range("2024-01-01", periods=n)
    wind = rng.uniform(0, 10, n)
    rows = pd.DataFrame({
        "city": "Delhi", "parameter": "pm25", "date": dates, "h": 1,
        "target_date": dates + pd.Timedelta("1D"), "today": np.log1p(50.0), "wind": wind,
        "target": (5 - wind) / 10 + rng.normal(0, 0.05, n)})
    return rows


def test_it_learns_what_the_wind_explains_and_beats_doing_nothing():
    rows = _rows()
    fitted = model.fit(rows.iloc[:1200], features=["today", "wind", "h"])
    out = fitted.predict(rows.iloc[1200:])
    actual = np.expm1(rows.iloc[1200:]["today"] + rows.iloc[1200:]["target"])
    assert np.abs(out["mid"] - actual).mean() < 0.4 * np.abs(50 - actual).mean()
    assert (out["low"] <= out["mid"]).all() and (out["mid"] <= out["high"]).all()


def test_the_range_holds_the_truth_about_as_often_as_it_claims():
    rows = _rows(2000)
    fitted = model.fit(rows.iloc[:1500], features=["today", "wind", "h"])
    test = rows.iloc[1500:]
    out = fitted.predict(test)
    actual = np.expm1(test["today"] + test["target"])
    inside = ((actual >= out["low"]) & (actual <= out["high"])).mean()
    assert 0.72 <= inside <= 0.90


def test_a_backtest_never_trains_on_what_it_is_about_to_predict():
    rows, seen = _rows(400), []

    def fit(train, features):
        seen.append(train["target_date"].max())
        return model.fit(train, features)

    out = backtest.walk_forward(rows, ["today", "wind", "h"], start="2024-12-01",
                                end="2025-01-31", fit=fit)
    assert seen == [s for s in seen if s < pd.Timestamp("2025-01-01")]
    assert seen[0] < pd.Timestamp("2024-12-01")
    assert out["date"].min() == pd.Timestamp("2024-12-01")


def test_skill_is_measured_against_tomorrow_equals_today():
    scored = pd.DataFrame({"parameter": "pm25", "h": 1, "actual": [20.0, 40.0],
                           "today_value": [10.0, 30.0], "mid": [15.0, 35.0],
                           "low": [10.0, 30.0], "high": [25.0, 45.0]})
    row = backtest.summarise(scored, by=["parameter"]).iloc[0]
    assert (row["mae"], row["mae_persistence"]) == (5.0, 10.0)
    assert row["skill"] == 0.5 and row["coverage"] == 1.0
