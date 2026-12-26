import pandas as pd
import pytest

from vayudata.build import FeedChanged, build, station_league


def _registry(n):
    return pd.DataFrame({"location_id": range(1, n + 1), "station_id": range(1, n + 1),
                         "city": "Delhi", "name": [f"s{i}" for i in range(1, n + 1)],
                         "provider": "CPCB", "is_reference": True, "lat": 28.6, "lon": 77.2})


def _write(raw, location, month, value):
    stamps = pd.date_range(f"{month}-05 00:00", periods=24, freq="h")
    (raw / str(location)).mkdir(parents=True, exist_ok=True)
    pd.DataFrame({"location_id": location, "sensors_id": location * 10,
                  "datetime": [t.isoformat() + "+05:30" for t in stamps], "parameter": "pm25",
                  "units": "ug/m3", "value": [value + i % 3 for i in range(24)]}
                 ).to_parquet(raw / str(location) / f"{month}.parquet")


def test_builds_the_tables_the_app_reads(tmp_path):
    for i in (1, 2, 3):
        _write(tmp_path / "raw", i, "2026-01", 50)
    build(_registry(3), tmp_path / "raw", tmp_path / "out", tmp_path / "hourly")
    city = pd.read_parquet(tmp_path / "out" / "daily_city.parquet")
    assert {"mean", "max", "count", "roll7", "mu", "sigma", "zscore", "anomaly",
            "n_stations", "trust"} <= set(city.columns)
    assert city["mean"].tolist() == [51.0] and city.trust.tolist() == ["A"]
    league = pd.read_parquet(tmp_path / "out" / "station_league.parquet")
    assert list(league.columns) == ["city", "location", "value"] and len(league) == 3
    assert (tmp_path / "out" / "daily_station.parquet").exists()


def test_one_sensor_jumping_is_named_in_the_report(tmp_path):
    _write(tmp_path / "raw", 1, "2026-01", 10)
    _write(tmp_path / "raw", 1, "2026-02", 900)
    report = build(_registry(1), tmp_path / "raw", tmp_path / "out", tmp_path / "hourly")
    assert report["sensor_jumps"][0]["sensor"] == 10


def test_many_sensors_jumping_together_stops_the_build(tmp_path):
    for i in range(1, 11):
        _write(tmp_path / "raw", i, "2026-01", 10)
        _write(tmp_path / "raw", i, "2026-02", 900)
    with pytest.raises(FeedChanged, match="pm25.*2026-02"):
        build(_registry(10), tmp_path / "raw", tmp_path / "out", tmp_path / "hourly")
    assert not (tmp_path / "out" / "daily_city.parquet").exists()


def test_a_provider_known_to_publish_broken_values_is_left_out(tmp_path):
    for i in (1, 2):
        _write(tmp_path / "raw", i, "2026-01", 50)
    registry = _registry(2)
    registry.loc[1, "provider"] = "Clean Air Catalyst"
    build(registry, tmp_path / "raw", tmp_path / "out", tmp_path / "hourly")
    assert pd.read_parquet(tmp_path / "out" / "daily_city.parquet").n_stations.tolist() == [1]


def test_a_month_of_impossible_co_is_left_out_without_stopping_the_build(tmp_path):
    for i in range(1, 11):
        for month, value in (("2018-02", 900), ("2018-03", 48000), ("2018-04", 900)):
            _write(tmp_path / "raw", i, month, value)
            f = tmp_path / "raw" / str(i) / f"{month}.parquet"
            pd.read_parquet(f).assign(parameter="co").to_parquet(f)
    build(_registry(10), tmp_path / "raw", tmp_path / "out", tmp_path / "hourly")
    city = pd.read_parquet(tmp_path / "out" / "daily_city.parquet")
    assert city.date.dt.month.tolist() == [2, 4] and city["mean"].max() < 1
    hours = pd.read_parquet(tmp_path / "hourly" / "Delhi.parquet")
    assert hours[hours.hour.dt.month == 3].impossible.all()


def _station_days(name, first, last, value):
    days = pd.date_range(first, last)
    winter = days.month.isin([11, 12, 1, 2])
    return pd.DataFrame({"city": "Delhi", "location": name, "date": days, "parameter": "pm25", "is_reference": True,
                         "mean": value * (1 + 3 * winter)})


def test_stations_are_ranked_on_the_days_they_share():
    stations = pd.concat([
        _station_days("dirty", "2026-01-01", "2026-12-20", 40), _station_days("middle", "2026-01-01", "2026-12-20", 30),
        _station_days("clean", "2026-01-01", "2026-12-20", 20),
        _station_days("winter only", "2026-10-15", "2026-12-20", 25),      # its plain average is the highest
        _station_days("silent", "2026-01-01", "2026-04-05", 50), _station_days("new", "2026-12-01", "2026-12-20", 90)])
    league = station_league(stations)
    assert league["location"].tolist() == ["dirty", "middle", "winter only", "clean"]
    assert list(league.columns) == ["city", "location", "value"]


def test_a_city_with_only_short_records_still_has_its_stations():
    assert station_league(_station_days("only", "2026-12-01", "2026-12-20", 30))["location"].tolist() == ["only"]
