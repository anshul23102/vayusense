import numpy as np
import pandas as pd

from vayudata.quality import flag, to_hourly

T0 = pd.Timestamp("2026-01-01")


def _series(values, parameter="pm25", station=1, city="A"):
    return pd.DataFrame({"station_id": station, "city": city, "parameter": parameter,
                         "hour": T0 + pd.to_timedelta(range(len(values)), unit="h"),
                         "value": np.asarray(values, float)})


def test_readings_become_hourly_means_and_impossible_readings_are_left_out():
    raw = pd.DataFrame({"parameter": "pm25", "units": "ug/m3", "value": [10.0, 20.0, -999.0],
                        "datetime": ["2026-01-01T10:00:00+05:30", "2026-01-01T10:15:00+05:30",
                                     "2026-01-01T10:30:00+05:30"]})
    out = to_hourly(raw, station_id=1, city="A")
    assert out.value.tolist() == [15.0]


def test_an_hour_with_only_impossible_readings_is_flagged_not_deleted():
    out = flag(_series([10, -999, 12]))
    assert out.impossible.tolist() == [False, True, False]
    assert out.valid.tolist() == [True, False, True] and len(out) == 3


def test_six_equal_hours_are_stuck_and_five_are_not():
    assert not flag(_series([1, 7, 7, 7, 7, 7, 2])).stuck.any()
    assert flag(_series([1, 7, 7, 7, 7, 7, 7, 2])).stuck.sum() == 6


def test_a_gap_in_time_ends_a_stuck_run():
    s = _series([7] * 8)
    s.loc[4:, "hour"] += pd.Timedelta("3h")
    assert not flag(s).stuck.any()


def test_a_one_hour_jump_is_a_spike():
    out = flag(_series([40, 42, 41, 600, 43, 40]))
    assert out.spike.tolist() == [False, False, False, True, False, False]


def test_a_rise_that_stays_is_not_a_spike():
    assert not flag(_series([40, 42, 41, 600, 590, 610])).spike.any()


def test_pm25_clearly_above_pm10_flags_both_but_keeps_them():
    both = pd.concat([_series([200]), _series([100], "pm10")])
    out = flag(both)
    assert out.pm_order.all() and out.valid.all()


def test_every_pollutant_zero_is_flagged():
    out = flag(pd.concat([_series([0, 5]), _series([0, 0], "no2")]))
    assert out[out.hour == T0].all_zero.all() and not out[out.hour != T0].all_zero.any()


def test_reading_at_the_instrument_maximum_is_marked_and_kept():
    out = flag(_series([1000.0]))
    assert out.at_limit.all() and out.valid.all()


def test_one_station_far_from_three_that_agree_is_flagged():
    frame = pd.concat([_series([v], station=i) for i, v in enumerate([50, 52, 48, 400], 1)])
    out = flag(frame).set_index("station_id")
    assert out.neighbour.to_dict() == {1: False, 2: False, 3: False, 4: True}
    assert out.valid.all()


def test_a_severe_episode_seen_by_every_station_stays_in():
    # Delhi in a bad winter week: very high, everywhere, rising over hours
    levels = [300, 450, 620, 780, 900, 880, 900, 860]
    frame = pd.concat([_series([v + 15 * i for v in levels], station=i) for i in range(4)])
    out = flag(frame)
    assert out.valid.all() and not out.neighbour.any() and not out.spike.any()
