import pandas as pd

from ml.history import recent


def test_forecasting_sees_only_the_unbroken_recent_history():
    # the public archive has almost nothing for 2023 and 2024
    daily = pd.DataFrame({"date": pd.to_datetime(["2018-05-01", "2024-12-31", "2025-01-01",
                                                  "2026-12-20"]), "mean": 1.0})
    assert recent(daily).date.dt.year.tolist() == [2025, 2026]
