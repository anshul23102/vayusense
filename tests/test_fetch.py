import pandas as pd
import pytest

from vayudata import fetch

OLD = "records/csv.gz/locationid=7/year=2020/month=03/location-7-20200301.csv.gz"
OLD2 = OLD.replace("0301", "0302")


def _rows(key):
    return pd.DataFrame({"location_id": 7, "sensors_id": 1, "datetime": "2020-03-01T01:00:00+05:30",
                         "parameter": ["pm25", "temperature"], "units": ["ug/m3", "c"],
                         "value": [10.0, 30.0], "lat": 1.0, "lon": 2.0})


def _run(tmp_path, keys, read=_rows, calls=None, **kw):
    def counted(key):
        if calls is not None:
            calls.append(key)
        return read(key)
    return fetch.fetch_months([7], raw_dir=tmp_path, list_keys=lambda p: keys, read_file=counted, **kw)


def test_stores_pollutant_rows_by_station_and_month(tmp_path):
    report = _run(tmp_path, [OLD])
    stored = pd.read_parquet(tmp_path / "7" / "2020-03.parquet")
    assert stored.parameter.tolist() == ["pm25"] and report.files == 1 and not report.failed


def test_a_stored_month_is_not_downloaded_again(tmp_path):
    calls = []
    _run(tmp_path, [OLD], calls=calls)
    _run(tmp_path, [OLD], calls=calls)
    assert calls == [OLD]


def test_a_month_that_gained_a_file_is_downloaded_again(tmp_path):
    calls = []
    _run(tmp_path, [OLD], calls=calls)
    _run(tmp_path, [OLD, OLD2], calls=calls)
    assert calls.count(OLD2) == 1


def test_a_failed_file_is_reported_and_retried_next_time(tmp_path):
    def broken(key):
        if key == OLD2:
            raise IOError("boom")
        return _rows(key)
    report = _run(tmp_path, [OLD, OLD2], read=broken)
    assert report.failed == [OLD2]
    calls = []
    _run(tmp_path, [OLD, OLD2], calls=calls)
    assert sorted(calls) == [OLD, OLD2]


def test_months_before_the_start_are_ignored(tmp_path):
    calls = []
    _run(tmp_path, [OLD.replace("2020", "2017")], calls=calls)
    assert calls == []


def test_a_nearly_full_disk_stops_the_run(tmp_path):
    with pytest.raises(RuntimeError, match="disk"):
        _run(tmp_path, [OLD], min_free_gb=10**9)
