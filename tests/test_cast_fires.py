import pandas as pd

from vayucast import fires


def _fires(*rows):
    return pd.DataFrame(rows, columns=["latitude", "longitude", "acq_date", "frp", "confidence", "type"])


CITY = {"Delhi": (28.6, 77.2)}


def test_fires_are_counted_near_the_city_and_split_by_direction():
    d = fires.city_features(_fires(
        (28.6, 75.2, "2025-11-01", 10.0, 90, 0),     # ~195 km west
        (30.6, 77.2, "2025-11-01", 5.0, 90, 0),      # ~222 km north
        (13.0, 80.2, "2025-11-01", 50.0, 90, 0),     # far away
    ), CITY)
    row = d.iloc[0]
    assert (row["city"], str(row["date"].date())) == ("Delhi", "2025-11-01")
    assert row["fires"] == 2 and row["fire_frp"] == 15.0
    assert row["fire_frp_west"] == 10.0 and row["fire_frp_north"] == 5.0


def test_weak_detections_and_fixed_heat_sources_are_dropped():
    d = fires.city_features(_fires(
        (28.6, 75.2, "2025-11-01", 10.0, 10, 0),     # low confidence
        (28.6, 75.2, "2025-11-01", 10.0, 90, 2),     # a factory or power plant
    ), CITY)
    assert d.empty
