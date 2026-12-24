import pandas as pd

from vayuanalysis import episodes


def _city(values, start="2026-11-01", city="Delhi"):
    return pd.DataFrame({"city": city, "parameter": "pm25",
                         "date": pd.date_range(start, periods=len(values)), "mean": values})


def test_a_run_of_very_poor_days_is_one_episode_even_with_one_day_dip():
    found = episodes.find(_city([50, 130, 200, 100, 150, 50, 50]))
    assert len(found) == 1
    e = found[0]
    assert (e["start"], e["end"], e["days"], e["peak"]) == ("2026-11-02", "2026-11-05", 3, 200.0)


def test_a_single_bad_day_is_not_an_episode():
    assert episodes.find(_city([50, 200, 50, 50, 200, 50])) == []


def test_days_missing_from_the_record_do_not_join_two_spells():
    d = _city([130, 130, 50, 50, 50, 50, 130, 130]).drop(index=[2, 3, 4, 5])
    assert len(episodes.find(d)) == 2
