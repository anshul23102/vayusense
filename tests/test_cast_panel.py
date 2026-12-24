import numpy as np
import pandas as pd
import pytest

from vayucast import panel


def _daily(values, start="2025-01-01", city="Delhi", parameter="pm25"):
    dates = pd.date_range(start, periods=len(values))
    return pd.DataFrame({"city": city, "parameter": parameter, "date": dates, "mean": values})


def _weather(n=60, leads=(0, 1, 3, 5, 7)):
    dates = pd.date_range("2025-01-01", periods=n)
    frames = [pd.DataFrame({"city": "Delhi", "date": dates, "lead": lead,
                            "wind": np.arange(n) + 100.0 * lead, "wind_u": 0.0, "wind_v": 0.0,
                            "rain": 0.0, "temp": 20.0, "rh": 50.0}) for lead in leads]
    return pd.concat(frames, ignore_index=True)


def test_the_target_is_the_change_from_today_in_logs():
    rows = panel.build(_daily([10.0] * 40 + [21.0]), _weather(), horizons=(1,))
    last = rows[rows["date"] == "2025-02-09"].iloc[0]          # the day before the jump
    assert last["target"] == pytest.approx(np.log1p(21) - np.log1p(10))
    assert last["today"] == pytest.approx(np.log1p(10))
    assert str(last["target_date"].date()) == "2025-02-10"


def test_days_are_counted_on_the_calendar_not_by_row():
    d = _daily([10.0] * 40).drop(index=20)                     # one missing day
    rows = panel.build(d, _weather(), horizons=(1,))
    assert "2025-01-20" not in set(rows.loc[rows["target"].notna(), "date"].astype(str))
    assert "2025-01-21" not in set(rows["date"].astype(str))   # nothing is issued without today


def test_each_horizon_gets_a_forecast_at_least_as_old_as_itself():
    rows = panel.build(_daily([10.0] * 40), _weather(), horizons=(1, 2, 7))
    one = rows[(rows["date"] == "2025-01-10")].set_index("h")
    day = lambda h: 9 + h                                      # index of the target day
    assert one.loc[1, "wind"] == day(1) + 100                  # forecast made 1 day before
    assert one.loc[2, "wind"] == day(2) + 300                  # never newer than the horizon
    assert one.loc[7, "wind"] == day(7) + 700


def test_reanalysis_stands_in_where_no_forecast_was_kept():
    rows = panel.build(_daily([10.0] * 40), _weather(leads=(0,)), horizons=(3,))
    assert rows[rows["date"] == "2025-01-10"].iloc[0]["wind"] == 12


def test_zero_readings_are_not_treated_as_clean_air():
    rows = panel.build(_daily([10.0] * 20 + [0.0] + [10.0] * 20), _weather(), horizons=(1,))
    assert "2025-01-21" not in set(rows["date"].astype(str))


def test_rows_for_the_newest_day_have_no_target_yet_but_are_kept():
    rows = panel.build(_daily([10.0] * 40), _weather(), horizons=(1,))
    newest = rows[rows["date"] == "2025-02-09"]
    assert len(newest) == 1 and newest["target"].isna().all()


def test_fires_up_to_today_are_summed_and_later_ones_are_not():
    fires = pd.DataFrame({"city": "Delhi", "date": pd.to_datetime(["2025-01-08", "2025-01-10", "2025-01-11"]),
                          "fires": [1, 2, 50], "fire_frp": [1.0, 2.0, 50.0],
                          "fire_frp_west": 0.0, "fire_frp_north": 0.0})
    rows = panel.build(_daily([10.0] * 40), _weather(), fires=fires, horizons=(1,))
    assert rows[rows["date"] == "2025-01-10"].iloc[0]["fires"] == 3


def test_the_live_forecast_fills_days_no_past_run_covers_yet():
    w = pd.concat([_weather(n=40, leads=(1,)), _weather(n=60, leads=(-1,))])
    rows = panel.build(_daily([10.0] * 40), w, horizons=(1,))
    assert rows[rows["date"] == "2025-02-09"].iloc[0]["wind"] == 40 - 100   # day 40, live file
    assert rows[rows["date"] == "2025-01-10"].iloc[0]["wind"] == 10 + 100   # the kept run wins
