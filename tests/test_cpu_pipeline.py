"""The Polars build must give the same tables as the pandas build."""
import numpy as np
import pandas as pd
import pytest

pytest.importorskip("polars")

from benchmark import cpu_pipeline  # noqa: E402
from vayudata import build as pandas_build  # noqa: E402

UNITS = {"pm25": "µg/m³", "pm10": "ug/m3", "no2": "ppb", "so2": "ug/m3", "o3": "ug/m3", "co": "ug/m3"}
LEVEL = {"pm25": 80, "pm10": 130, "no2": 30, "so2": 12, "o3": 40, "co": 700}


def _raw(tmp_path):
    rng = np.random.default_rng(7)
    registry, sensor = [], 0
    stamps = pd.date_range("2025-01-01", "2025-03-20", freq="30min", tz="Asia/Kolkata")
    for station in range(1, 11):
        city = "Delhi" if station <= 7 else "Pune"
        registry.append({"location_id": station, "station_id": station, "city": city,
                         "name": f"S{station}", "provider": "CPCB", "is_reference": station != 10})
        frames = []
        for parameter, level in LEVEL.items():
            sensor += 1
            value = np.round(level * (1 + 0.1 * np.sin(np.arange(len(stamps)) / 48))
                             + rng.integers(-3, 4, len(stamps)), 1).astype(float)
            for start in rng.integers(0, len(stamps) - 40, 12):
                kind = rng.integers(0, 6)
                if kind == 0:
                    value[start:start + 20] = value[start]          # stuck
                elif kind == 1:
                    value[start:start + 2] = value[start] * 20      # spike
                elif kind == 2:
                    value[start:start + 6] = -1                     # impossible
                elif kind == 3:
                    value[start:start + 8] = 0                      # zeros
                elif kind == 4:
                    value[start:start + 10] = 990                   # at limit, out of line
                else:
                    value[start:start + 30] = np.nan
            if parameter == "co" and station == 2:
                value[:1400] = 0.9                                   # mg labelled ug
            if parameter == "co" and station == 3:
                value[1500:2900] *= 60                               # broken scale month
            if station == 4:
                value[2000:2012] = 0                                 # whole station dead
            frame = pd.DataFrame({
                "location_id": station, "sensors_id": sensor,
                "datetime": [t.isoformat() for t in stamps], "parameter": parameter,
                "units": UNITS[parameter], "value": value})
            keep = rng.random(len(frame)) > 0.04
            frames.append(frame[keep])
        everything = pd.concat(frames, ignore_index=True)
        everything = pd.concat([everything, everything.iloc[:50]], ignore_index=True)
        (tmp_path / "raw" / str(station)).mkdir(parents=True)
        everything.to_parquet(tmp_path / "raw" / str(station) / "2025-01.parquet", index=False)
    return pd.DataFrame(registry)


@pytest.fixture(scope="module")
def both(tmp_path_factory):
    tmp = tmp_path_factory.mktemp("cpu")
    registry = _raw(tmp)
    a = pandas_build.build(registry, tmp / "raw", tmp / "pd", tmp / "pd_hourly")
    b = cpu_pipeline.build(registry, tmp / "raw", tmp / "pl", tmp / "pl_hourly")
    return tmp, a, b


def test_every_rule_is_exercised(both):
    _, report, _ = both
    assert all(report["flags"][name] > 0 for name in
               ["impossible", "stuck", "spike", "all_zero", "pm_order", "at_limit", "neighbour"])


def test_flag_counts_and_jumps_match(both):
    _, a, b = both
    assert a == b


@pytest.mark.parametrize("table", ["daily_city", "daily_station", "station_league"])
def test_tables_match(both, table):
    tmp, _, _ = both
    assert not cpu_pipeline.differences(tmp / "pd", tmp / "pl", table)
