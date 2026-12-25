"""The refresh only replaces the data when it is newer and nothing went missing."""
import pandas as pd
import pytest

from vayudata.refresh_check import check


def table(path, last, cities=("Delhi", "Mumbai"), days=100):
    rows = [{"city": c, "date": d} for c in cities for d in pd.date_range(end=last, periods=days)]
    pd.DataFrame(rows).to_parquet(path)
    return path


def test_newer_data_is_published_and_the_same_data_is_not(tmp_path):
    old = table(tmp_path / "old.parquet", "2026-12-20")
    assert check(old, table(tmp_path / "new.parquet", "2026-12-27", days=107)) is True
    assert check(old, table(tmp_path / "same.parquet", "2026-12-20")) is False


@pytest.mark.parametrize("kwargs", [{"cities": ("Delhi",), "days": 300}, {"days": 90}])
def test_a_rebuild_that_lost_data_is_refused(tmp_path, kwargs):
    old = table(tmp_path / "old.parquet", "2026-12-20")
    with pytest.raises(ValueError):
        check(old, table(tmp_path / "new.parquet", "2026-12-27", **kwargs))
