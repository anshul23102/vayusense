import numpy as np
import pandas as pd

from vayucast import model, serve


def _daily(days=200, end="2026-12-20", city="Delhi"):
    dates = pd.date_range(end=end, periods=days)
    values = 50 + 10 * np.sin(np.arange(days) / 5)
    return pd.DataFrame({"city": city, "parameter": "pm25", "date": dates, "mean": values,
                         "roll7": values})


def _weather():
    dates = pd.date_range("2026-01-01", "2026-12-31")
    return pd.concat([pd.DataFrame({
        "city": "Delhi", "date": dates, "lead": lead, "wind": 5.0, "wind_u": 0.0, "wind_v": 0.0,
        "rain": 0.0, "temp": 25.0, "rh": 50.0}) for lead in (1, 3, 7)])


def test_it_returns_a_score_and_seven_days_with_a_range_for_each_series():
    out = serve.build(_daily(), _weather())
    assert out["scores"][("Delhi", "pm25")] > 0
    f = out["forecasts"]
    assert list(f["date"])[0] == "2026-12-21" and len(f) == 13
    assert set(f["method"]) == {"weather_model"}
    assert (f["low"] <= f["value"]).all() and (f["value"] <= f["high"]).all()


def test_the_scored_days_are_never_trained_on():
    seen = []

    def fit(train, features):
        seen.append(train["target_date"].max())
        return model.fit(train, features)

    serve.build(_daily(), _weather(), fit=fit)
    first_scored_day = pd.Timestamp("2026-12-20") - pd.Timedelta(days=23)
    assert min(seen) < first_scored_day


def test_a_series_whose_scored_days_are_old_gets_no_score():
    daily = pd.concat([_daily(), _daily(end="2026-08-01", city="Imphal")])
    out = serve.build(daily, _weather())
    assert ("Imphal", "pm25") not in out["scores"]


def test_each_reason_says_which_data_it_was_made_from():
    daily = _daily()
    drivers = serve.build(daily, _weather())["drivers"]
    assert drivers and {d["made_from"] for d in drivers} == {str(pd.to_datetime(daily["date"]).max().date())}
    assert all(d["date"] > d["made_from"] for d in drivers)
