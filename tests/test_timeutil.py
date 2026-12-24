import pandas as pd

from vayudata.timeutil import ist_hour_and_day


def test_late_utc_evening_is_the_next_indian_day():
    hour, day = ist_hour_and_day(pd.Series(["2026-12-09T19:00:00+00:00"]))
    assert hour.iloc[0] == pd.Timestamp("2026-12-10 00:00")
    assert day.iloc[0] == pd.Timestamp("2026-12-10")


def test_just_after_indian_midnight_stays_on_that_day():
    hour, day = ist_hour_and_day(pd.Series(["2026-12-10T00:30:00+05:30"]))
    assert hour.iloc[0] == pd.Timestamp("2026-12-10 00:00")
    assert day.iloc[0] == pd.Timestamp("2026-12-10")


def test_unreadable_stamp_is_nat():
    hour, day = ist_hour_and_day(pd.Series(["junk"]))
    assert pd.isna(hour.iloc[0]) and pd.isna(day.iloc[0])
