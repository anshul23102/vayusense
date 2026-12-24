"""Put every reading into one unit per pollutant: CO in mg/m3, all others in ug/m3.

The unit label cannot be trusted on its own. Until 7 December 2026 India's government feed
labelled CO, NO2 and SO2 "ppb" while the values were already mg/m3 (CO) and ug/m3 (NO2, SO2):
medians match the correctly labelled readings on both sides of the switch. From 8 December the
labels are right and CO arrives in ug/m3, about 1000 times the old number. Readings from other
providers labelled ppb or ppm are taken at their word and converted.

A combination that is not listed here raises: a stopped build is recoverable, a silently wrong
number is not.
"""
from __future__ import annotations

import numpy as np
import pandas as pd

GOVERNMENT_FEEDS = {"CPCB", "caaqm", "data.gov.in"}
# g/mol; 24.45 L is the volume of one mole of gas at 25 C and 1 atm.
MOLAR_MASS = {"co": 28.01, "no2": 46.01, "so2": 64.07, "o3": 48.00}
MOLAR_VOLUME = 24.45
_MISLABELLED = {"co", "no2", "so2"}
_PARTICLES = {"pm25", "pm10"}
# Urban CO is hundreds of ug/m3. Some government sensors, mostly September 2021 to April 2022,
# published mg/m3 numbers (about 0.5 to 2) under a ug/m3 label; in the downloaded data almost
# no sensor-month falls between 5 and 50, so this boundary separates the two cleanly.
CO_LOOKS_LIKE_MILLIGRAMS = 20
# mg/m3. Winter months in the dirtiest Indian cities have medians of a few mg/m3.
CO_IMPOSSIBLE_MEDIAN = 20


class UnknownUnit(ValueError):
    """A pollutant/unit/provider combination with no conversion rule."""


def _clean(label) -> str:
    if not isinstance(label, str):
        return ""
    # both the micro sign and the Greek letter mu appear in feeds
    return (label.strip().lower().replace("\u00b5", "u").replace("\u03bc", "u")
            .replace("\u00b3", "3"))


def _factor(parameter: str, label: str, government: bool) -> float:
    """Multiplier that takes a reading with this label to the canonical unit."""
    if parameter in MOLAR_MASS or parameter in _PARTICLES:
        if label == "ug/m3":
            return 0.001 if parameter == "co" else 1.0
        if label == "mg/m3":
            return 1.0 if parameter == "co" else 1000.0
    if parameter in MOLAR_MASS and label in ("ppb", "ppm"):
        if government:
            if label == "ppb" and parameter in _MISLABELLED:
                return 1.0
        if not government or (parameter == "o3" and label == "ppm"):
            ppb = 1000.0 if label == "ppm" else 1.0
            micrograms = ppb * MOLAR_MASS[parameter] / MOLAR_VOLUME
            return micrograms * (0.001 if parameter == "co" else 1.0)
    raise UnknownUnit(f"no conversion for {parameter!r} labelled {label!r}"
                      f"{' from a government feed' if government else ''}")


def relabel_milligram_co(df: pd.DataFrame) -> pd.DataFrame:
    """Copy of `df` in which government CO that is evidently mg/m3 says so.

    Judged per sensor and month on the median, so one low reading changes nothing.
    Needs sensors_id, datetime, parameter, units, value; `provider` is optional.
    """
    government = (df["provider"].isna() | df["provider"].isin(GOVERNMENT_FEEDS)
                  if "provider" in df.columns else True)
    co = df[(df["parameter"] == "co") & government]
    co = co[co["units"].map(_clean) == "ug/m3"]
    median = co.groupby(["sensors_id", co["datetime"].str[:7]])["value"].transform("median")
    out = df.copy()
    out.loc[median.index[median < CO_LOOKS_LIKE_MILLIGRAMS], "units"] = "mg/m3"
    return out


def broken_co_scale(df: pd.DataFrame) -> pd.Series:
    """Rows of CO sensor-months whose median is impossible, after normalising.

    In March 2018 government CO arrived 36 to 83 times too high, with no single factor to
    undo it. Needs sensors_id, datetime, parameter and normalised value.
    """
    co = df[df["parameter"] == "co"]
    median = co.groupby(["sensors_id", co["datetime"].str[:7]])["value"].transform("median")
    out = pd.Series(False, index=df.index)
    out.loc[median.index[median > CO_IMPOSSIBLE_MEDIAN]] = True
    return out


def factor(parameter: str, label: str, government: bool = True) -> float:
    """Multiplier that takes one reading with this label to the canonical unit."""
    return _factor(parameter, _clean(label), government)


def normalise(df: pd.DataFrame) -> pd.DataFrame:
    """Copy of `df` with `value` in canonical units and `units` saying which.

    Needs columns parameter, units, value. A `provider` column is optional; readings with no
    provider are treated as government feed, which is where all of this project's gas readings
    come from.
    """
    out = df.copy()
    if "provider" in out.columns:
        government = out["provider"].isna() | out["provider"].isin(GOVERNMENT_FEEDS)
    else:
        government = pd.Series(True, index=out.index)
    keys = pd.DataFrame({"p": out["parameter"].astype(str), "u": out["units"],
                         "g": government.to_numpy(bool)}, index=out.index)
    # a handful of distinct combinations, however many million rows
    codes = keys.groupby(["p", "u", "g"], sort=False, dropna=False).ngroup()
    combos = keys[~codes.duplicated()]
    factors = np.array([_factor(p, _clean(u), g) for p, u, g in
                        combos.itertuples(index=False, name=None)])
    out["value"] = out["value"].astype(float) * factors[codes.to_numpy()]
    out["units"] = np.where(out["parameter"] == "co", "mg/m3", "ug/m3")
    return out
