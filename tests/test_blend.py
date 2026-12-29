"""The half-and-half forecast: the weather model averaged with a pretrained one."""
import json

import numpy as np
import pandas as pd
import pytest

import agents.tools as tools
from ml import bench
from tests.test_bench_extra import _daily as bench_daily
from tests.test_cast_serve import _daily, _weather
from vayucast import serve


def _flat(value):
    asked = []

    def second(daily, weather, rows, keys):
        asked.extend(keys)
        return {k: np.tile([value - 10, value, value + 10], (13, 1)).astype(float) for k in keys}
    return second, asked


def test_the_blend_is_the_average_of_both_models_and_their_ranges():
    alone = serve.build(_daily(), _weather())["forecasts"]
    second, _ = _flat(90.0)
    out = serve.build(_daily(), _weather(), second=second)
    blend = out["blend"]["forecasts"]
    assert set(blend["method"]) == {"blend"} and len(blend) == 13
    np.testing.assert_allclose(blend["value"], (alone["value"] + 90) / 2, atol=0.11)
    np.testing.assert_allclose(blend["low"], (alone["low"] + 80) / 2, atol=0.11)
    np.testing.assert_allclose(blend["high"], (alone["high"] + 100) / 2, atol=0.11)
    pd.testing.assert_frame_equal(out["forecasts"], alone)


def test_the_blend_is_scored_on_the_same_held_out_days():
    second, asked = _flat(50.0)
    out = serve.build(_daily(), _weather(), second=second)
    assert out["blend"]["scores"].keys() == out["scores"].keys()
    issued = sorted(d for _, _, d in asked)
    # eight folds of three days, each issued the day before it starts, and today's forecast
    assert issued[0] == pd.Timestamp("2026-12-20") - pd.Timedelta(days=24)
    assert issued[-1] == pd.Timestamp("2026-12-20") and len(issued) == 9


def test_without_a_second_model_there_is_no_blend():
    assert serve.build(_daily(), _weather())["blend"] is None


def test_the_bench_stores_the_blend_beside_the_others():
    one = lambda method, mae: {"scores": {("Delhi", "pm25"): mae}, "forecasts": pd.DataFrame([{
        "city": "Delhi", "parameter": "pm25", "method": method, "date": "2026-05-31",
        "value": 1.0, "low": 0.5, "high": 2.0}])}
    out, forecasts = bench.run_bench(bench_daily(), extra={
        **one("weather_model", 0.02), "blend": one("blend", 0.01)})
    assert out["series"][0]["mae"]["blend"] == 0.01 and "blend" in out["methods"]
    assert {"weather_model", "blend"} <= set(forecasts["method"])


def test_the_app_serves_the_blend_even_when_another_method_won_the_short_test():
    stored = pd.DataFrame({"method": ["naive", "gbt", "blend"]})
    assert tools._served_method(stored, {"naive": 1.0, "gbt": 2.0, "blend": 3.0}) == "blend"
    # stored but not scored on the latest days: the year-long test still speaks for it
    assert tools._served_method(stored, {"naive": 1.0, "gbt": 2.0}) == "blend"


@pytest.fixture
def stored_blend(monkeypatch):
    fc = tools._forecasts()
    rows = fc[(fc["city"] == "Delhi") & (fc["parameter"] == "pm25") & (fc["method"] == "naive")]
    scores = json.loads(json.dumps(tools._bench()))
    entry = next(s for s in scores["series"] if (s["city"], s["parameter"]) == ("Delhi", "pm25"))
    entry["mae"] = {"naive": 9.0, "gbt": 12.0, "blend": 10.0}
    entry["winner"] = "naive"
    scores["methods"] = bench.METHOD_LABELS
    monkeypatch.setattr(tools, "_forecasts", lambda: pd.concat(
        [fc[fc["method"] != "blend"], rows.assign(method="blend")]))
    monkeypatch.setattr(tools, "_bench", lambda: scores)


def test_the_answer_says_why_the_blend_is_served_and_what_beat_it(stored_blend):
    out = json.loads(tools.get_forecast("Delhi", "pm25", 3))
    assert out["method"] == "blend" and out["backtest_mae"] == 10.0
    assert "year-long test" in out["methodology"]
    assert "Naive persistence scored lower" in out["methodology"]
    assert "beat" not in out["methodology"]
    assert "4 times in 5" in out["range_note"]
