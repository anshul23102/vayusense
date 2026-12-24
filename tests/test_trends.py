import numpy as np
import pandas as pd
import pytest

from vayuanalysis import trends


def _world(emissions_b=1.0, wind_b=0.0, seed=0, noise=0.1, n_stations=3):
    """Two years in which pollution is emissions times a wind effect."""
    rng = np.random.default_rng(seed)
    frames, weather = [], []
    for year, level, extra in [(2025, 1.0, 0.0), (2026, emissions_b, wind_b)]:
        dates = pd.date_range(f"{year}-01-01", f"{year}-12-20")
        wind = rng.uniform(4, 12, len(dates)) + extra
        value = 100 * level * np.exp(-0.1 * wind + rng.normal(0, noise, len(dates)))
        frames += [pd.DataFrame({"city": "Delhi", "parameter": "pm25", "station_id": i,
                                 "date": dates, "mean": value, "is_reference": True})
                   for i in range(1, n_stations + 1)]
        weather.append(pd.DataFrame({"city": "Delhi", "date": dates, "wind": wind, "wind_u": 0.0,
                                     "wind_v": 0.0, "rain": 0.0, "temp": 25.0, "rh": 60.0}))
    return pd.concat(frames, ignore_index=True), pd.concat(weather, ignore_index=True)


def test_a_drop_helped_by_wind_is_split_into_the_two_parts():
    stations, weather = _world(emissions_b=0.8, wind_b=2.0)
    r = trends.compare(stations, weather, "Delhi", "pm25", 2025, 2026)
    assert r["adjusted_pct"] == pytest.approx(-20, abs=4)
    assert r["observed_pct"] < -30
    assert r["weather_pct"] == pytest.approx(-18, abs=5)
    assert r["low_pct"] < r["adjusted_pct"] < r["high_pct"] < 0
    assert r["verdict"] == "fell"


def test_weather_alone_is_not_reported_as_progress():
    stations, weather = _world(wind_b=2.0)
    r = trends.compare(stations, weather, "Delhi", "pm25", 2025, 2026)
    assert r["observed_pct"] < -10
    assert abs(r["adjusted_pct"]) < 4 and r["verdict"] == "no clear change"


def test_a_station_present_in_only_one_year_does_not_move_the_result():
    stations, weather = _world()
    dirty = stations[stations["date"].dt.year == 2026].assign(station_id=9, mean=1000.0)
    r = trends.compare(pd.concat([stations, dirty]), weather, "Delhi", "pm25", 2025, 2026)
    assert abs(r["observed_pct"]) < 5 and r["stations"] == 3


def test_too_little_data_gives_no_answer():
    stations, weather = _world()
    short = stations[stations["date"].dt.month <= 3]
    assert trends.compare(short, weather, "Delhi", "pm25", 2025, 2026) is None


def test_one_station_is_not_enough_to_speak_for_a_city():
    stations, weather = _world(emissions_b=0.5, n_stations=1)
    r = trends.compare(stations, weather, "Delhi", "pm25", 2025, 2026)
    assert r["verdict"] == "too few stations" and r["adjusted_pct"] < -40
