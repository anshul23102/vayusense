import json

import agents.tools as tools
from ml.bench import METHOD_LABELS


def _clear_caches():
    for fn in (tools._forecasts, tools._bench):
        fn.cache_clear()


def _pin_today(monkeypatch):
    """The day after the data ends, so the count of upcoming days never depends on the calendar."""
    from datetime import timedelta
    end = tools._daily()["date"].max().date()
    monkeypatch.setattr(tools, "_today", lambda: end + timedelta(days=1))


def test_get_forecast_serves_winner_with_citation(monkeypatch):
    _clear_caches()
    _pin_today(monkeypatch)
    out = json.loads(tools.get_forecast("Delhi", "pm25", 3))
    assert "error" not in out
    assert out["method"] in METHOD_LABELS
    assert out["method_label"]
    assert out["methods_compared"] >= 3
    assert isinstance(out["backtest_mae"], float)
    assert len(out["forecast"]) == 3
    assert "fallback" not in out


def test_get_forecast_falls_back_when_artifacts_missing(monkeypatch):
    _clear_caches()
    _pin_today(monkeypatch)
    monkeypatch.setattr(tools, "_forecasts", lambda: (_ for _ in ()).throw(FileNotFoundError()))
    out = json.loads(tools.get_forecast("Delhi", "pm25", 3))
    assert out["method"] == "damped_trend"
    assert out["fallback"] is True
    assert len(out["forecast"]) == 3


def test_get_forecast_bench_shape():
    _clear_caches()
    out = json.loads(tools.get_forecast_bench("Delhi", "pm25"))
    assert out["series"]["winner"] in out["series"]["mae"]
    assert set(out["methods"]) >= {"naive", "damped_trend", "gbt"}
    assert out["fold_scheme"]["n_folds"] == 8


def test_get_forecast_bench_unknown_city():
    _clear_caches()
    out = json.loads(tools.get_forecast_bench("Atlantis", "pm25"))
    assert "error" in out
