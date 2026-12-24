import numpy as np
import pandas as pd

from ml import bench


def _daily():
    dates = pd.date_range("2026-01-01", periods=150)
    values = 50 + 10 * np.sin(np.arange(150) / 3)
    return pd.DataFrame({"city": "Delhi", "parameter": "pm25", "date": dates, "mean": values,
                         "roll7": values})


def test_an_outside_model_competes_and_its_forecasts_are_stored():
    extra = {"scores": {("Delhi", "pm25"): 0.01},
             "forecasts": pd.DataFrame([{"city": "Delhi", "parameter": "pm25",
                                         "method": "weather_model", "date": "2026-05-31",
                                         "value": 1.0, "low": 0.5, "high": 2.0}])}
    out, forecasts = bench.run_bench(_daily(), None, extra=extra)
    assert out["series"][0]["winner"] == "weather_model"
    assert "weather_model" in out["methods"]
    assert "weather_model" in set(forecasts["method"])
