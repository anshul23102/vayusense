import pandas as pd
import pytest

from vayucast import run


def test_cams_is_corrected_by_how_far_it_was_off_up_to_the_issue_day():
    dates = pd.date_range("2026-01-01", periods=40)
    daily = pd.DataFrame({"city": "Delhi", "parameter": "pm25", "date": dates,
                          "mean": [100.0] * 30 + [500.0] * 10})
    cams = pd.DataFrame({"city": "Delhi", "parameter": "pm25", "date": dates, "cams": 50.0})
    scored = pd.DataFrame({"city": "Delhi", "parameter": "pm25",
                           "date": [dates[29]], "target_date": [dates[32]]})
    out = run.with_cams(scored, daily, cams)
    assert out["cams_raw"].iloc[0] == 50.0
    assert out["cams_corrected"].iloc[0] == pytest.approx(100.0)   # nothing after the issue day


def test_without_enough_overlap_there_is_no_corrected_value():
    dates = pd.date_range("2026-01-01", periods=5)
    daily = pd.DataFrame({"city": "Delhi", "parameter": "pm25", "date": dates, "mean": 100.0})
    cams = daily.drop(columns="mean").assign(cams=50.0)
    scored = pd.DataFrame({"city": "Delhi", "parameter": "pm25",
                           "date": [dates[1]], "target_date": [dates[3]]})
    assert run.with_cams(scored, daily, cams)["cams_corrected"].isna().all()
