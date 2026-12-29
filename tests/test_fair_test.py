"""The model comparison must not let any forecast see past its issue day."""
import numpy as np
import pandas as pd

from benchmark import fair_test
from vayucast import panel, pretrained

DATES = pd.date_range("2025-01-01", periods=60)
ISSUE = DATES[40]


def _daily(after=1.0):
    frames = []
    for city, level in [("Delhi", 100.0), ("Noida", 80.0), ("Chennai", 20.0)]:
        mean = level + np.arange(len(DATES), dtype=float)
        mean[41:] *= after
        frames.append(pd.DataFrame({"city": city, "parameter": "pm25", "date": DATES, "mean": mean}))
    return pd.concat(frames, ignore_index=True)


def _weather(after=1.0):
    frames = []
    for city in ["Delhi", "Noida", "Chennai"]:
        for lead in (1, 3, 7):
            w = pd.DataFrame({"city": city, "date": DATES, "lead": lead})
            for i, name in enumerate(panel.WEATHER):
                w[name] = lead * 100 + i + np.arange(len(DATES)) / 100
                # what was forecast for days long after the issue day is not knowable then
                w.loc[w["date"] > ISSUE + pd.Timedelta(days=7), name] *= after
            frames.append(w)
    return pd.concat(frames, ignore_index=True)


def _inputs(daily, weather, horizon=7):
    rows = panel.build(daily, weather)
    keys = [("Delhi", "pm25", ISSUE)]
    return pretrained.inputs(daily, weather, rows, keys, log=True, use_weather=True,
                                    context_days=30, horizon=horizon)


def test_context_ends_on_the_issue_day():
    (item,) = _inputs(_daily(), _weather())
    assert len(item["target"]) == 30
    assert item["target"][-1] == np.log1p(100.0 + 40)
    assert len(item["past_covariates"]["wind"]) == 30
    assert len(item["future_covariates"]["wind"]) == 7


def test_future_weather_is_the_forecast_that_existed_then():
    (item,) = _inputs(_daily(), _weather())
    # one day ahead uses the lead 1 forecast, two and three lead 3, four to seven lead 7
    assert [int(v // 100) for v in item["future_covariates"]["wind"]] == [1, 3, 3, 7, 7, 7, 7]


def test_days_past_a_week_use_weather_issued_a_week_before_them():
    """Day 7 + n from a late archive is fair only when today is at least n days after its end:
    its weather was issued n days after the archive's last day, never later."""
    (item,) = _inputs(_daily(), _weather(), horizon=13)
    assert [int(v // 100) for v in item["future_covariates"]["wind"]][7:] == [7] * 6


def test_nothing_after_the_issue_day_reaches_the_model():
    (a,), (b,) = _inputs(_daily(), _weather()), _inputs(_daily(after=9), _weather(after=9))
    np.testing.assert_array_equal(a["target"], b["target"])
    for part in ("past_covariates", "future_covariates"):
        for name in panel.WEATHER:
            np.testing.assert_array_equal(a[part][name], b[part][name])


def test_nearby_cities_use_only_the_issue_day():
    near = {"Delhi": ["Noida"], "Noida": ["Delhi"], "Chennai": []}
    rows = panel.build(_daily(after=9), _weather())
    out = fair_test.add_neighbours(rows, near)
    at = out[(out["date"] == ISSUE) & (out["h"] == 3)].set_index("city")["region"]
    assert at["Delhi"] == np.log1p(80.0 + 40) - np.log1p(100.0 + 40)
    assert np.isnan(at["Chennai"])


def test_weights_and_winners_come_from_the_selection_period_only():
    base = {"city": "Delhi", "parameter": "pm25", "h": 1}
    select = pd.DataFrame([{**base, "actual": 10.0, "a": 10.0, "b": 14.0}])
    test = pd.DataFrame([{**base, "actual": 10.0, "a": 30.0, "b": 10.0}])
    assert fair_test.best_weight(select, "a", "b") == 1.0
    assert list(fair_test.per_series_choice(select, test, ["a", "b"])) == [30.0]
