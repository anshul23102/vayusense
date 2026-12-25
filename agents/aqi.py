"""India's National Air Quality Index, as published by CPCB (pure functions).

Breakpoints: the government's launch release,
https://www.pib.gov.in/newsite/printrelease.aspx?relid=110654
PM, NO2, SO2 are 24-hour values and O3, CO 8-hour ones. The app has daily means
and single live readings, so callers must say the method was applied to those."""
from __future__ import annotations

import math

import numpy as np
import pandas as pd

# (low, high) concentration for Good .. Very poor. ug/m3, except CO in mg/m3.
BREAKPOINTS: dict[str, list[tuple[float, float]]] = {
    "pm25": [(0, 30), (31, 60), (61, 90), (91, 120), (121, 250)],
    "pm10": [(0, 50), (51, 100), (101, 250), (251, 350), (351, 430)],
    "no2":  [(0, 40), (41, 80), (81, 180), (181, 280), (281, 400)],
    "o3":   [(0, 50), (51, 100), (101, 168), (169, 208), (209, 748)],
    "co":   [(0.0, 1.0), (1.1, 2.0), (2.1, 10.0), (10.1, 17.0), (17.1, 34.0)],
    "so2":  [(0, 40), (41, 80), (81, 380), (381, 800), (801, 1600)],
}
AQI_BANDS = [(0, 50), (51, 100), (101, 200), (201, 300), (301, 400), (401, 500)]
CATEGORIES = [
    {"key": "good", "label": "Good", "color": "#3dfc9e"},
    {"key": "satisfactory", "label": "Satisfactory", "color": "#ffc247"},
    {"key": "moderate", "label": "Moderately polluted", "color": "#ff9640"},
    {"key": "poor", "label": "Poor", "color": "#ff5c85"},
    {"key": "very_poor", "label": "Very poor", "color": "#ef4fc0"},
    {"key": "severe", "label": "Severe", "color": "#c93a5a"},
]
MIN_POLLUTANTS = 3  # CPCB: at least three, one of them PM2.5 or PM10
_MW = {"no2": 46.006, "so2": 64.066, "o3": 48.0, "co": 28.01}
# decimals the table is printed to
_DECIMALS = {"pm25": 0, "pm10": 0, "o3": 0, "so2": 0, "no2": 0, "co": 1}
# How the processed archive stores each parameter
ARCHIVE_UNITS = {"pm25": "ugm3", "pm10": "ugm3", "no2": "ugm3",
                 "o3": "ugm3", "so2": "ugm3", "co": "mgm3"}

_UNIT_ALIASES = {"µg/m³": "ugm3", "ug/m3": "ugm3", "mg/m³": "mgm3", "mg/m3": "mgm3",
                 "ppb": "ppb", "ppm": "ppm", "ugm3": "ugm3", "mgm3": "mgm3"}

# Display names for the internal pollutant codes. A bare .upper() renders
# "pm25" as "PM25", which is wrong anywhere a human reads it.
POLLUTANT_LABELS = {"pm25": "PM2.5", "pm10": "PM10", "no2": "NO2",
                    "o3": "O3", "so2": "SO2", "co": "CO"}
# Display forms of the archive's unit codes, for the same reason.
UNIT_LABELS = {"ugm3": "µg/m³", "mgm3": "mg/m³", "ppb": "ppb", "ppm": "ppm"}


def pollutant_label(code: str) -> str:
    return POLLUTANT_LABELS.get((code or "").lower(), (code or "").upper())


def unit_label(code: str) -> str:
    return UNIT_LABELS.get((code or "").lower(), code)


def to_cpcb_unit(parameter: str, value: float, unit: str = "ugm3") -> float | None:
    """Convert to the table's unit: ug/m3, or mg/m3 for CO (25 C, 1 atm)."""
    unit = _UNIT_ALIASES.get(unit)
    if unit is None or parameter not in BREAKPOINTS:
        return None
    if parameter in ("pm25", "pm10"):
        return float(value)  # ug/m3 across all our sources
    if unit == "ugm3":
        ugm3 = float(value)
    elif unit == "mgm3":
        ugm3 = float(value) * 1000.0
    else:  # ppb or ppm
        ppb = float(value) * (1000.0 if unit == "ppm" else 1.0)
        ugm3 = ppb * _MW[parameter] / 24.45
    return ugm3 / 1000.0 if parameter == "co" else ugm3


def _round(parameter: str, value: float) -> float:
    q = 10 ** _DECIMALS[parameter]
    return math.floor(value * q + 0.5) / q


def pollutant_aqi(parameter: str, value: float, unit: str = "ugm3") -> int | None:
    if value is None or value < 0:
        return None
    conc = to_cpcb_unit(parameter, value, unit)
    if conc is None:
        return None
    conc = _round(parameter, conc)
    table = BREAKPOINTS[parameter]
    for (c_lo, c_hi), (i_lo, i_hi) in zip(table, AQI_BANDS):
        if conc <= c_hi:
            return round((i_hi - i_lo) / (c_hi - c_lo) * (conc - c_lo) + i_lo)
    # Severe has no printed upper bound: carry the Very poor slope on, up to 500
    c_lo, c_hi = table[-1]
    return min(500, max(401, round(400 + (conc - c_hi) * 100 / (c_hi - c_lo))))


def concentration_for(parameter: str, sub_aqi: float) -> float:
    """The concentration behind a sub-index, in the table's unit: the inverse of
    pollutant_aqi, for feeds that publish only the sub-index."""
    table = BREAKPOINTS[parameter]
    for (c_lo, c_hi), (i_lo, i_hi) in zip(table, AQI_BANDS):
        if sub_aqi <= i_hi:
            return max(c_lo, c_lo + (sub_aqi - i_lo) * (c_hi - c_lo) / (i_hi - i_lo))
    c_lo, c_hi = table[-1]
    return c_hi + (sub_aqi - 400) * (c_hi - c_lo) / 100


def overall_aqi(concs: dict[str, float], units: dict[str, str]) -> tuple[int, str, dict[str, int]]:
    subs: dict[str, int] = {}
    for p, v in concs.items():
        a = pollutant_aqi(p, v, units.get(p, "ugm3"))
        if a is not None:
            subs[p] = a
    if len(subs) < MIN_POLLUTANTS or not ({"pm25", "pm10"} & set(subs)):
        raise ValueError("too few pollutants for an index")
    dominant = max(subs, key=subs.get)
    return subs[dominant], dominant, subs


def category(aqi: int) -> dict:
    for (lo, hi), cat in zip(AQI_BANDS, CATEGORIES):
        if lo <= aqi <= hi:
            return dict(cat)
    return dict(CATEGORIES[-1])


def daily_index(daily: pd.DataFrame) -> pd.DataFrame:
    """The index of every city and day in the archive: columns city, date, aqi. The same
    numbers as overall_aqi day by day, worked out by column because the live server is slow."""
    parts = []
    for p, his in ((p, [hi for _, hi in t]) for p, t in BREAKPOINTS.items()):
        rows = daily[(daily["parameter"] == p) & (daily["mean"] >= 0)]
        conc = rows["mean"].to_numpy(float)
        if ARCHIVE_UNITS[p] == "mgm3":
            conc = conc * 1000.0 / 1000.0  # the round trip to_cpcb_unit makes
        q = 10 ** _DECIMALS[p]
        conc = np.floor(conc * q + 0.5) / q
        band = np.searchsorted(his, conc)
        lo, hi = np.array(BREAKPOINTS[p]).T
        i_lo, i_hi = np.array(AQI_BANDS[:len(his)]).T
        b = np.minimum(band, len(his) - 1)
        sub = np.rint((i_hi[b] - i_lo[b]) / (hi[b] - lo[b]) * (conc - lo[b]) + i_lo[b])
        severe = np.clip(np.rint(400 + (conc - hi[-1]) * 100 / (hi[-1] - lo[-1])), 401, 500)
        parts.append(pd.DataFrame({"city": rows["city"].to_numpy(), "date": rows["date"].to_numpy(),
                                   "aqi": np.where(band < len(his), sub, severe).astype(int),
                                   "pm": p in ("pm25", "pm10")}))
    days = pd.concat(parts).groupby(["city", "date"], sort=True).agg(
        aqi=("aqi", "max"), n=("aqi", "size"), pm=("pm", "any")).reset_index()
    return days[(days["n"] >= MIN_POLLUTANTS) & days["pm"]][["city", "date", "aqi"]].reset_index(drop=True)
