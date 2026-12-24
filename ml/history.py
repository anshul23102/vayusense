"""Which part of the archive the forecasters learn from.

The data now goes back to 2018, but the public archive has almost nothing for 2023 and 2024,
and these models treat consecutive rows as consecutive days. Until they handle the gap, they
see only the unbroken part.
"""
from __future__ import annotations

import pandas as pd

FROM = "2025-01-01"


def recent(daily: pd.DataFrame) -> pd.DataFrame:
    return daily[pd.to_datetime(daily["date"]) >= pd.Timestamp(FROM)].reset_index(drop=True)
