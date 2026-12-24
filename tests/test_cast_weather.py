import pandas as pd
import pytest

from vayucast import weather


def _payload(suffix=""):
    times = [f"2025-01-01T{h:02d}:00" for h in range(24)] + ["2025-01-02T00:00"]
    hourly = {"time": times,
              "wind_speed_10m" + suffix: [10.0] * 24 + [99.0],
              "wind_direction_10m" + suffix: [270.0] * 25,   # from the west
              "precipitation" + suffix: [0.5] * 24 + [99.0],
              "temperature_2m" + suffix: [20.0] * 25,
              "relative_humidity_2m" + suffix: [50.0] * 25}
    return {"hourly": hourly}


def test_hours_become_one_day_with_rain_summed_and_wind_split():
    d = weather.to_daily(_payload(), city="Delhi", leads=(0,))
    row = d.iloc[0]
    assert (row["city"], str(row["date"].date()), row["lead"]) == ("Delhi", "2025-01-01", 0)
    assert row["rain"] == pytest.approx(12.0)
    assert row["wind"] == pytest.approx(10.0)
    assert row["wind_u"] == pytest.approx(10.0)          # blowing towards the east
    assert row["wind_v"] == pytest.approx(0.0, abs=1e-9)


def test_a_day_with_too_few_hours_is_left_out():
    d = weather.to_daily(_payload(), city="Delhi", leads=(0,))
    assert len(d) == 1                                    # 2 January has one hour


def test_each_lead_is_its_own_row():
    a, b = _payload("_previous_day1")["hourly"], _payload("_previous_day3")["hourly"]
    d = weather.to_daily({"hourly": {**a, **b}}, city="Delhi", leads=(1, 3))
    assert sorted(d["lead"].unique()) == [1, 3]


def test_hours_without_a_value_do_not_count():
    p = _payload()
    p["hourly"]["wind_speed_10m"] = [None] * 25
    assert weather.to_daily(p, city="Delhi", leads=(0,)).empty


def test_a_file_already_fetched_is_not_asked_for_again(tmp_path):
    calls = []

    def get(url, params):
        calls.append(params)
        return _payload()

    for _ in range(2):
        d = weather.cached(tmp_path / "x.parquet", "u", {"a": 1},
                           lambda p: weather.to_daily(p, "Delhi", (0,)), get=get)
    assert len(calls) == 1 and isinstance(d, pd.DataFrame)


def test_a_rate_limit_is_waited_out_and_retried():
    waits, answers = [], [(429, {"reason": "Minutely limit"}), (200, {"ok": 1})]
    out = weather.get_json("u", {}, send=lambda u, p: answers.pop(0), sleep=waits.append)
    assert out == {"ok": 1} and waits


def test_a_long_span_is_asked_for_in_half_years():
    assert weather.half_years("2024-01-01", "2025-03-10") == [
        ("2024-01-01", "2024-06-30"), ("2024-07-01", "2024-12-31"), ("2025-01-01", "2025-03-10")]


def test_a_file_that_ends_too_early_is_fetched_again(tmp_path):
    calls = []

    def get(url, params):
        calls.append(params)
        return _payload()                       # only reaches 1 January 2025

    fetch = lambda until: weather.cached(tmp_path / "x.parquet", "u", {}, lambda p: weather.to_daily(
        p, "Delhi", (0,)), get=get, until=until)
    fetch("2025-01-01")
    fetch("2025-01-01")
    assert len(calls) == 1
    fetch("2025-03-01")
    assert len(calls) == 2
