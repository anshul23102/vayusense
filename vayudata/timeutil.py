"""Hours and days in Indian time, so a day is the day people lived through."""
from __future__ import annotations

import pandas as pd

IST = "Asia/Kolkata"


def ist_hour_and_day(stamps: pd.Series) -> tuple[pd.Series, pd.Series]:
    """(hour, day) as naive Indian-time timestamps; unreadable stamps give NaT."""
    local = (pd.to_datetime(stamps, errors="coerce", utc=True, format="ISO8601")
             .dt.tz_convert(IST).dt.tz_localize(None))
    return local.dt.floor("h"), local.dt.floor("D")
