import pandas as pd

from vayudata.aggregate import FLAG_COLUMNS, city_daily, station_daily

DAY = pd.Timestamp("2026-01-05")


def _hours(station, value, n=24, per_city="A", parameter="pm25", valid=True):
    return pd.DataFrame({"station_id": station, "city": per_city, "parameter": parameter,
                         "hour": DAY + pd.to_timedelta(range(n), unit="h"), "value": float(value),
                         "valid": valid, "impossible": False, "stuck": False, "spike": False,
                         "all_zero": False, "pm_order": False, "at_limit": False,
                         "neighbour": False})


def test_fifteen_valid_hours_are_not_a_day():
    assert station_daily(_hours(1, 50, n=15)).empty
    assert len(station_daily(_hours(1, 50, n=16))) == 1


def test_every_station_counts_once_however_often_it_reports():
    frame = pd.concat([_hours(1, 100), _hours(2, 10), _hours(3, 40)])
    out = city_daily(station_daily(frame)).iloc[0]
    assert out["mean"] == 40 and out.n_stations == 3 and out["count"] == 72


def test_one_station_is_grade_c():
    assert city_daily(station_daily(_hours(1, 50))).iloc[0].trust == "C"


def test_three_agreeing_clean_stations_are_grade_a():
    frame = pd.concat([_hours(i, 50 + i) for i in range(3)])
    assert city_daily(station_daily(frame)).iloc[0].trust == "A"


def test_two_stations_are_grade_b():
    frame = pd.concat([_hours(i, 50) for i in range(2)])
    assert city_daily(station_daily(frame)).iloc[0].trust == "B"


def test_a_repeated_station_hour_is_counted_once():
    out = station_daily(pd.concat([_hours(1, 50), _hours(1, 50)]))
    assert out["count"].tolist() == [24]


def test_invalid_hours_are_left_out_and_counted_as_flagged():
    frame = _hours(1, 50)
    frame.loc[:3, ["valid", "spike"]] = [False, True]
    frame.loc[:3, "value"] = 900.0
    out = station_daily(frame).iloc[0]
    assert out["mean"] == 50 and out["count"] == 20 and out.flagged_share == 4 / 24


def test_eight_hour_maximum():
    frame = _hours(1, 1.0, parameter="co")
    frame.loc[8:15, "value"] = 5.0
    assert station_daily(frame).iloc[0].max_8h == 5.0


def test_eight_hour_maximum_stays_with_its_pollutant_when_a_station_lacks_one():
    """The first station has no CO; the second one's CO must not take another's average."""
    hours = pd.date_range("2025-01-01", periods=24, freq="h")
    frame = pd.concat([pd.DataFrame({
        "station_id": station, "city": "Delhi", "parameter": parameter, "hour": hours,
        "value": value, "valid": True, **{f: False for f in FLAG_COLUMNS}})
        for station, parameter, value in [(1, "pm25", 50.0), (2, "co", 1.0), (2, "pm25", 80.0)]])
    out = station_daily(frame).set_index(["station_id", "parameter"])["max_8h"]
    assert out.to_dict() == {(1, "pm25"): 50.0, (2, "co"): 1.0, (2, "pm25"): 80.0}
