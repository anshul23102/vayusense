import pandas as pd
import pytest

from vayudata import stations

CITIES = {"A": {"coordinates": "28.60,77.20", "radius": 25000},
          "B": {"coordinates": "28.40,77.30", "radius": 25000}}


def _loc(i, lat, lon, provider="CPCB", monitor=True):
    return {"id": i, "name": f"s{i}", "provider": {"name": provider}, "isMonitor": monitor,
            "coordinates": {"latitude": lat, "longitude": lon}}


def test_every_page_is_read(monkeypatch):
    monkeypatch.setattr(stations, "PAGE_SIZE", 2)
    pages = {1: [_loc(1, 28.60, 77.20), _loc(2, 28.61, 77.20)], 2: [_loc(3, 28.62, 77.20)]}
    out = stations.discover({"A": CITIES["A"]}, get=lambda p: {"results": pages.get(p["page"], [])})
    assert sorted(out.location_id) == [1, 2, 3]


def test_a_station_found_from_two_cities_belongs_to_the_nearest():
    found = {"results": [_loc(1, 28.41, 77.30)]}
    out = stations.discover(CITIES, get=lambda p: found)
    assert out.city.tolist() == ["B"]


def test_government_feeds_and_monitors_are_reference():
    found = {"results": [_loc(1, 28.6, 77.2, "CPCB", False), _loc(2, 28.6, 77.2, "AirNow", True),
                         _loc(3, 28.6, 77.2, "AirGradient", False)]}
    out = stations.discover({"A": CITIES["A"]}, get=lambda p: found).set_index("location_id")
    assert out.is_reference.to_dict() == {1: True, 2: True, 3: False}


def _frame(rows):
    return pd.DataFrame(rows, columns=["location_id", "city", "lat", "lon"])


@pytest.mark.parametrize("metres, joined", [(150, True), (250, False)])
def test_nearby_ids_become_one_station(metres, joined):
    out = stations.join_nearby(_frame([[9, "A", 28.6, 77.2], [5, "A", 28.6 + metres / 111_195, 77.2]]))
    assert (out.station_id.nunique() == 1) is joined
    if joined:
        assert set(out.station_id) == {5}


def test_ids_in_different_cities_never_join():
    out = stations.join_nearby(_frame([[1, "A", 28.6, 77.2], [2, "B", 28.6, 77.2]]))
    assert out.station_id.tolist() == [1, 2]
